import { onlineManager } from "@tanstack/react-query";
import "@testing-library/jest-dom";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import React from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import CoordTable from "../../components/coord_interface/CoordTable";
import * as api from "../../utils/api";
import { testQueryClient, testQueryClientWrapper } from "../utils";

const makeStudent = (id: number, name: string, numUnexcused: number, dayTime: string) => ({
  id,
  name,
  email: `${name.toLowerCase()}@berkeley.edu`,
  numUnexcused,
  section: id * 10,
  mentorName: "Some Mentor",
  dayTime
});

const makeMentor = (id: number, name: string, numStudents: number) => ({
  id,
  name,
  email: `${name.toLowerCase()}@berkeley.edu`,
  numStudents,
  section: id * 10,
  family: "Family",
  dayTime: "Mon 01:00PM"
});

let students: ReturnType<typeof makeStudent>[];
const mentors = [makeMentor(1, "Mia", 1), makeMentor(2, "Max", 10), makeMentor(3, "Moe", 2)];

let dropSpy: jest.SpyInstance;
/** Status codes for dropping specific students; anything else succeeds. */
let dropStatuses: { [id: number]: number };

const respond = (status: number, body: unknown = null) =>
  ({ ok: status < 400, status, json: async () => body }) as Response;

beforeEach(() => {
  testQueryClient.clear();
  // don't wait between retries
  testQueryClient.setDefaultOptions({ queries: { retry: false, retryDelay: 0 } });
  students = [
    makeStudent(1, "Alice", 0, "Mon 01:00PM"),
    makeStudent(2, "Bob", 3, "Tue 01:00PM"),
    makeStudent(3, "Carol", 12, "Mon 03:00PM")
  ];
  dropStatuses = {};
  jest
    .spyOn(api, "fetchNormalized")
    .mockImplementation(async endpoint => respond(200, endpoint.includes("students") ? [...students] : mentors));
  dropSpy = jest.spyOn(api, "fetchWithMethod").mockImplementation(async endpoint => {
    const id = Number(endpoint.split("/")[1]);
    const status = dropStatuses[id] ?? 204;
    if (status < 400) {
      students = students.filter(student => student.id !== id);
    }
    return respond(status);
  });
});

const renderTable = async (path = "/coord/1/students") => {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="coord/:id/students" element={<CoordTable />} />
        <Route path="coord/:id/mentors" element={<CoordTable />} />
      </Routes>
    </MemoryRouter>,
    { wrapper: testQueryClientWrapper }
  );
  await screen.findByRole("checkbox", { name: path.includes("students") ? "Select Alice" : "Select Mia" });
};

const visibleNames = () =>
  screen
    .getAllByRole("checkbox", { name: /^Select (?!all)/ })
    .map(checkbox => checkbox.getAttribute("aria-label")?.replace("Select ", ""));

const select = (name: string) => fireEvent.click(screen.getByRole("checkbox", { name: `Select ${name}` }));
const clickButton = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const search = (value: string) => fireEvent.change(screen.getByRole("textbox"), { target: { value } });

const confirmDrop = (count: number) => {
  const label = `Drop ${count} student${count === 1 ? "" : "s"}`;
  // unlike real clicks, fireEvent.click does not focus the button
  screen.getByRole("button", { name: label }).focus();
  clickButton(label);
  const modal = within(document.querySelector(".modal") as HTMLElement);
  const dropButton = modal.getByRole("button", { name: label });
  expect(dropButton).toBeDisabled();
  fireEvent.click(modal.getByRole("checkbox"));
  expect(dropButton).toBeEnabled();
  fireEvent.click(dropButton);
};

describe("CoordTable filters", () => {
  it("should compare absences as numbers", async () => {
    await renderTable();
    clickButton("3+");
    expect(visibleNames()).toEqual(["Bob", "Carol"]);
    clickButton("1");
    expect(screen.getByText("No data found...")).toBeInTheDocument();
  });

  it("should combine the search with filters", async () => {
    await renderTable();
    clickButton("Mon");
    expect(visibleNames()).toEqual(["Alice", "Carol"]);
    search("CAROL");
    expect(visibleNames()).toEqual(["Carol"]);
    // clear the day filter
    clickButton("Day: Mon");
    search("");
    expect(visibleNames()).toEqual(["Alice", "Bob", "Carol"]);
  });

  it("should match section sizes exactly and sort them numerically", async () => {
    await renderTable("/coord/1/mentors");
    expect(screen.getAllByRole("button", { name: /^\d+$/ }).map(button => button.textContent)).toEqual([
      "1",
      "2",
      "10"
    ]);
    clickButton("1");
    expect(visibleNames()).toEqual(["Mia"]);
    expect(screen.queryByRole("button", { name: /^Drop/ })).not.toBeInTheDocument();
  });

  it.each(["students", "mentors"])("should link back to the course from the %s list", async list => {
    await renderTable(`/coord/1/${list}`);
    expect(screen.getByRole("link", { name: "Back to course" })).toHaveAttribute("href", "/courses/1");
  });

  it("should reset the selection when switching lists", async () => {
    await renderTable();
    select("Alice");
    clickButton("See Mentors");
    expect(await screen.findByRole("checkbox", { name: "Select Mia" })).not.toBeChecked();
    expect(screen.queryByText(/selected/)).not.toBeInTheDocument();
  });

  it("should show an error if the list cannot be loaded", async () => {
    jest.spyOn(api, "fetchNormalized").mockResolvedValue(respond(403));
    render(
      <MemoryRouter initialEntries={["/coord/1/students"]}>
        <Routes>
          <Route path="coord/:id/students" element={<CoordTable />} />
        </Routes>
      </MemoryRouter>,
      { wrapper: testQueryClientWrapper }
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("do not have permission");
  });
});

describe("CoordTable selection", () => {
  it("should toggle when clicking on a row", async () => {
    await renderTable();
    fireEvent.click(screen.getByText("Alice"));
    expect(screen.getByRole("checkbox", { name: "Select Alice" })).toBeChecked();
    fireEvent.click(screen.getByText("Alice"));
    expect(screen.getByRole("checkbox", { name: "Select Alice" })).not.toBeChecked();
  });

  it("should keep the selection while searching, and report hidden rows", async () => {
    await renderTable();
    select("Alice");
    search("bob");
    expect(screen.getByText(/1 selected \(1 not shown\)/)).toBeInTheDocument();
    // only selects visible rows
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
    search("");
    expect(screen.getByRole("checkbox", { name: "Select Alice" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Select Bob" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Select Carol" })).not.toBeChecked();
  });
});

describe("Dropping students", () => {
  it("should only show the drop button with a selection", async () => {
    await renderTable();
    expect(screen.queryByRole("button", { name: /^Drop/ })).not.toBeInTheDocument();
    select("Alice");
    expect(screen.getByRole("button", { name: "Drop 1 student" })).toBeInTheDocument();
  });

  it("should not drop anyone when cancelled", async () => {
    await renderTable();
    select("Alice");
    clickButton("Drop 1 student");
    expect(screen.getByText("Mentor: Some Mentor · Section: Mon 01:00PM")).toBeInTheDocument();
    clickButton("Cancel");
    expect(document.querySelector(".modal")).not.toBeInTheDocument();
    expect(dropSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("checkbox", { name: "Select Alice" })).toBeChecked();
  });

  it("should drop exactly the selected students and update the list", async () => {
    await renderTable();
    select("Alice");
    select("Carol");
    confirmDrop(2);
    await waitFor(() => expect(document.querySelector(".modal")).not.toBeInTheDocument());
    expect(dropSpy.mock.calls).toEqual(
      [1, 3].map(id => [`students/${id}/drop`, "PATCH", { section: id * 10, banned: false, blacklisted: false }])
    );
    expect(visibleNames()).toEqual(["Bob"]);
    expect(screen.queryByText(/selected/)).not.toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveFocus();
  });

  it.each([403, 409, 500])("should continue after a %d and report who was not dropped", async status => {
    dropStatuses = { 1: status };
    await renderTable();
    select("Alice");
    select("Bob");
    confirmDrop(2);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Alice");
    expect(alert).not.toHaveTextContent("Bob");
    expect(screen.getByText("1 student dropped successfully.")).toBeInTheDocument();
    expect(dropSpy).toHaveBeenCalledTimes(2);
    clickButton("Back to list");
    expect(visibleNames()).toEqual(["Alice", "Carol"]);
    // the failed student stays selected
    expect(screen.getByRole("checkbox", { name: "Select Alice" })).toBeChecked();
  });

  it("should drop one student at a time, and continue after a network error", async () => {
    await renderTable();
    let rejectFirst: (error: Error) => void = () => undefined;
    dropSpy.mockImplementationOnce(() => new Promise((_, reject) => (rejectFirst = reject)));
    select("Alice");
    select("Bob");
    confirmDrop(2);
    await screen.findByRole("button", { name: "Dropping..." });
    expect(dropSpy).toHaveBeenCalledTimes(1);
    // cannot be closed while dropping
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(screen.getByRole("dialog")).toHaveFocus();

    rejectFirst(new TypeError("Failed to fetch"));
    expect(await screen.findByRole("alert")).toHaveTextContent("alice@berkeley.educould not reach the server");
    expect(dropSpy).toHaveBeenCalledTimes(2);
  });

  it("should report failures when offline, instead of dropping later", async () => {
    await renderTable();
    select("Alice");
    dropSpy.mockRejectedValue(new TypeError("Failed to fetch"));
    onlineManager.setOnline(false);
    try {
      confirmDrop(1);
      expect(await screen.findByRole("alert")).toHaveTextContent("could not reach the server");
      expect(dropSpy).toHaveBeenCalledTimes(1);
    } finally {
      onlineManager.setOnline(true);
    }
  });

  it("should warn if the list cannot be refreshed after dropping", async () => {
    await renderTable();
    select("Alice");
    const fetchSpy = jest.spyOn(api, "fetchNormalized").mockResolvedValue(respond(500));
    confirmDrop(1);
    expect(await screen.findByText(/may be out of date/)).toBeInTheDocument();
    expect(visibleNames()).toEqual(["Bob", "Carol"]);

    fetchSpy.mockImplementation(async () => respond(200, [...students]));
    clickButton("Try again");
    await waitFor(() => expect(screen.queryByText(/may be out of date/)).not.toBeInTheDocument());
  });

  it("should hide the list if access to it is lost", async () => {
    await renderTable();
    select("Alice");
    jest.spyOn(api, "fetchNormalized").mockResolvedValue(respond(403));
    confirmDrop(1);
    expect(await screen.findByText(/do not have permission to view/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("should keep keyboard focus inside of the dialog", async () => {
    await renderTable();
    select("Alice");
    const openButton = screen.getByRole("button", { name: "Drop 1 student" });
    openButton.focus();
    fireEvent.click(openButton);
    const dialog = screen.getByRole("dialog", { name: "Drop 1 student?" });
    expect(dialog).toHaveFocus();
    // the drop button is disabled, so cancel is last
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(within(dialog).getByRole("checkbox")).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(openButton).toHaveFocus();
  });
});

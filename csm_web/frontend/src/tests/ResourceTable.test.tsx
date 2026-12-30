import { act, fireEvent, render, screen, within } from "@testing-library/react";
import React from "react";

import { ResourceTable } from "../components/resource_aggregation/ResourceTable";
import { Resource } from "../components/resource_aggregation/ResourceTypes";
import { useCreateResourceMutation, useResources, useUpdateResourceMutation } from "../utils/queries/resources";
import { Role } from "../utils/types";
import { Roles } from "../utils/user";

jest.mock("../utils/queries/resources", () => ({
  useResources: jest.fn(),
  useCreateResourceMutation: jest.fn(),
  useUpdateResourceMutation: jest.fn(),
  useDeleteResourceMutation: jest.fn()
}));

const worksheet = (id: number, name: string, startTime: string, solutionStartTime: string | null = null) => ({
  id,
  resource: 1,
  name,
  worksheetFile: `/media/${id}.pdf`,
  solutionFile: "",
  startTime,
  solutionStartTime
});

const coordinatorRoles = {
  [Role.COORDINATOR]: new Set([1]),
  [Role.MENTOR]: new Set(),
  [Role.STUDENT]: new Set()
} as unknown as Roles;

function mockWorksheets(worksheets: Resource["worksheets"]) {
  const resources: Resource[] = [{ id: 1, weekNum: 3, date: "2024-01-15", topics: "Trees", worksheets, links: [] }];
  (useResources as jest.Mock).mockReturnValue({ data: resources, isSuccess: true });
}

describe("ResourceTable scheduled worksheets", () => {
  beforeEach(() => {
    jest.useFakeTimers().setSystemTime(new Date("2024-01-15T20:00:00Z"));
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it("lists scheduled worksheets separately, soonest first, until they are published", () => {
    mockWorksheets([
      worksheet(1, "Published", "2024-01-15T19:00:00Z"),
      worksheet(2, "Later", "2024-01-17T20:00:00Z"),
      worksheet(3, "Sooner", "2024-01-15T20:30:00Z")
    ]);
    const { container } = render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    const table = within(container.querySelector(".resource-table") as HTMLElement);
    const scheduledItems = () => within(screen.getByRole("region")).getAllByRole("listitem");

    expect(scheduledItems()).toHaveLength(2);
    expect(scheduledItems()[0].textContent).toContain("Sooner");
    expect(scheduledItems()[0].textContent).toMatch(/12:30\sPM PST/);
    expect(scheduledItems()[1].textContent).toContain("Later");
    expect(table.queryByText("Published")).not.toBeNull();
    expect(table.queryByText("Sooner")).toBeNull();

    act(() => {
      jest.advanceTimersByTime(30 * 60 * 1000 + 1);
    });

    expect(scheduledItems()).toHaveLength(1);
    expect(table.queryByText("Sooner")).not.toBeNull();
  });

  it("keeps an open edit form when a refetch returns new signed links", () => {
    const signedWorksheet = (signature: string) => ({
      ...worksheet(1, "Published", "2024-01-15T19:00:00Z"),
      worksheetFile: `/media/1.pdf?signature=${signature}`
    });
    mockWorksheets([signedWorksheet("old")]);
    const { container, rerender } = render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    fireEvent.click(screen.getByLabelText("Toggle Edit"));
    fireEvent.click(container.querySelector(".resource-button") as HTMLElement);
    fireEvent.change(screen.getByDisplayValue("Trees"), { target: { value: "Graphs" } });

    mockWorksheets([signedWorksheet("new")]);
    rerender(<ResourceTable courseID={1} roles={coordinatorRoles} />);

    expect(screen.queryByDisplayValue("Graphs")).not.toBeNull();
    expect(screen.getByText("Published").getAttribute("href")).toContain("signature=old");
  });

  it("lists a scheduled solution separately from its published worksheet", () => {
    mockWorksheets([
      { ...worksheet(1, "Published", "2024-01-15T19:00:00Z", "2024-01-15T21:00:00Z"), solutionFile: "/media/sol.pdf" }
    ]);
    const { container } = render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    const table = within(container.querySelector(".resource-table") as HTMLElement);

    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByRole("listitem").textContent).toContain("Published (Solutions)");
    expect(table.queryByText("Published")).not.toBeNull();
    expect(table.queryByText("Solutions")).toBeNull();

    act(() => {
      jest.advanceTimersByTime(60 * 60 * 1000 + 1);
    });
    expect(screen.queryByRole("region")).toBeNull();
    expect(table.queryByText("Solutions")).not.toBeNull();
  });

  it("keeps the existing schedule when saving an edit, and can change it", async () => {
    const mutateAsync = jest.fn().mockResolvedValue(undefined);
    (useUpdateResourceMutation as jest.Mock).mockReturnValue({ mutateAsync });
    mockWorksheets([
      { ...worksheet(1, "Worksheet", "2024-01-17T20:00:00Z"), solutionFile: "/media/sol.pdf" },
      worksheet(2, "Published", "2024-01-15T19:00:00Z")
    ]);
    const { container } = render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    fireEvent.click(screen.getByLabelText("Toggle Edit"));
    fireEvent.click(container.querySelector(".resource-button") as HTMLElement);

    // times are displayed in Pacific Time
    expect(screen.getByDisplayValue("2024-01-17T12:00")).not.toBeNull();

    // a solution can't be published before its worksheet
    const [option, publishedOption] = screen.getAllByLabelText("Publish") as HTMLSelectElement[];
    expect(option.value).toBe("later");
    expect(publishedOption.value).toBe("now");
    fireEvent.change(option, { target: { value: "separate" } });
    const solutionTime = screen.getByLabelText("Solution (Pacific Time)");
    const saveButton = screen.getByText("Save") as HTMLButtonElement;
    fireEvent.change(solutionTime, { target: { value: "2024-01-16T12:00" } });
    expect(screen.queryByText("Solution can't be published before the worksheet")).not.toBeNull();
    expect(saveButton.disabled).toBe(true);
    fireEvent.change(solutionTime, { target: { value: "" } });
    expect(saveButton.disabled).toBe(true);
    fireEvent.change(solutionTime, { target: { value: "2024-01-18T12:00" } });
    expect(saveButton.disabled).toBe(false);

    await act(async () => {
      fireEvent.click(saveButton);
    });
    const formData: FormData = mutateAsync.mock.calls[0][0];
    expect(formData.get("worksheets[0][startTime]")).toBe("2024-01-17T12:00");
    expect(formData.get("worksheets[0][solutionStartTime]")).toBe("2024-01-18T12:00");
    expect(formData.get("worksheets[1][startTime]")).toBe("null");
    expect(formData.get("worksheets[1][solutionStartTime]")).toBe("null");
  });

  it("asks only for the times needed by each publish option", () => {
    mockWorksheets([{ ...worksheet(1, "Worksheet", "2024-01-15T19:00:00Z"), solutionFile: "/media/sol.pdf" }]);
    const { container } = render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    fireEvent.click(screen.getByLabelText("Toggle Edit"));
    fireEvent.click(container.querySelector(".resource-button") as HTMLElement);
    const choose = (value: string) => {
      fireEvent.change(screen.getByLabelText("Publish"), { target: { value } });
      return screen.queryAllByLabelText(/Pacific Time/).map(input => (input as HTMLInputElement).value);
    };

    expect(choose("solutionLater")).toEqual(["2024-01-15T12:15"]);
    expect(screen.queryByLabelText("Solution (Pacific Time)")).not.toBeNull();
    fireEvent.change(screen.getByLabelText("Solution (Pacific Time)"), { target: { value: "2024-01-18T12:00" } });
    expect(choose("separate")).toEqual(["2024-01-15T12:15", "2024-01-18T12:00"]);
    expect(choose("later")).toEqual(["2024-01-15T12:15"]);
    expect(choose("now")).toEqual([]);
  });

  it("schedules a new worksheet, and shows errors from the server", async () => {
    const mutateAsync = jest.fn().mockRejectedValue(new Error("Something is wrong"));
    (useCreateResourceMutation as jest.Mock).mockReturnValue({ mutateAsync });
    mockWorksheets([]);
    render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    fireEvent.click(screen.getByText("Add Resource"));
    fireEvent.change(screen.getByPlaceholderText("Topics"), { target: { value: "Graphs" } });
    fireEvent.click(screen.getByText("Add Worksheet"));
    fireEvent.change(screen.getByPlaceholderText("Worksheet Name"), { target: { value: "New" } });
    // without a solution, only the worksheet can be scheduled
    const option = screen.getByLabelText("Publish") as HTMLSelectElement;
    expect([...option.options].map(({ value }) => value)).toEqual(["now", "later"]);
    fireEvent.change(option, { target: { value: "later" } });

    await act(async () => {
      fireEvent.click(screen.getByText("Save"));
    });
    const formData: FormData = mutateAsync.mock.calls[0][0];
    // the next quarter hour, in Pacific Time
    expect(formData.get("worksheets[0][startTime]")).toBe("2024-01-15T12:15");
    expect(screen.queryByText("Something is wrong")).not.toBeNull();
    expect(screen.queryByDisplayValue("Graphs")).not.toBeNull();
  });

  it("hides the scheduled section when nothing is scheduled", () => {
    mockWorksheets([worksheet(1, "Published", "2024-01-15T19:00:00Z")]);
    render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    expect(screen.queryByRole("region")).toBeNull();
  });
});

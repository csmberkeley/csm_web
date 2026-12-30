import { act, fireEvent, render, screen, within } from "@testing-library/react";
import React from "react";

import { ResourceTable } from "../components/resource_aggregation/ResourceTable";
import { Resource } from "../components/resource_aggregation/ResourceTypes";
import { useResources } from "../utils/queries/resources";
import { Role } from "../utils/types";
import { Roles } from "../utils/user";

jest.mock("../utils/queries/resources", () => ({
  useResources: jest.fn(),
  useCreateResourceMutation: jest.fn(),
  useUpdateResourceMutation: jest.fn(),
  useDeleteResourceMutation: jest.fn()
}));

const worksheet = (id: number, name: string, startTime: string) => ({
  id,
  resource: 1,
  name,
  worksheetFile: `/media/${id}.pdf`,
  solutionFile: "",
  startTime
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

  it("hides the scheduled section when nothing is scheduled", () => {
    mockWorksheets([worksheet(1, "Published", "2024-01-15T19:00:00Z")]);
    render(<ResourceTable courseID={1} roles={coordinatorRoles} />);
    expect(screen.queryByRole("region")).toBeNull();
  });
});

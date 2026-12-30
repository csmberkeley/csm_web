import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";

import { ResourcePublishModal } from "../components/resource_aggregation/ResourcePublishModal";

describe("ResourcePublishModal", () => {
  beforeEach(() => {
    jest.useFakeTimers().setSystemTime(new Date("2024-01-15T20:00:00Z"));
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it("keeps the existing schedule by default", () => {
    const onConfirm = jest.fn();
    render(
      <ResourcePublishModal onConfirm={onConfirm} onCancel={jest.fn()} scheduledPublishAt="2024-01-17T20:30:00Z" />
    );
    fireEvent.click(screen.getByText("Schedule & Save"));
    expect(onConfirm.mock.calls[0][0]).toEqual({ publishAt: "2024-01-17T20:30:00.000Z" });
  });

  it("defaults to posting now when nothing is scheduled", () => {
    const onConfirm = jest.fn();
    render(<ResourcePublishModal onConfirm={onConfirm} onCancel={jest.fn()} />);
    fireEvent.click(screen.getByText("Publish & Save"));
    expect(onConfirm.mock.calls[0][0]).toEqual({ publishAt: null });
  });
});

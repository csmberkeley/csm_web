import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";

import MentorProfile from "../components/MentorProfile";
import { SectionMentor } from "../utils/types";

const mentor: SectionMentor = {
  id: 1,
  name: "Ada Lovelace",
  email: "",
  section: 1,
  pronouns: "She/her",
  bio: "Hi, I like math!",
  profilePhoto: null
};

describe("MentorProfile", () => {
  it("should open and close the profile", () => {
    render(<MentorProfile mentor={mentor} />);
    expect(screen.queryByText(mentor.bio)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Ada Lovelace" }));
    expect(screen.queryByText(mentor.bio)).not.toBeNull();
    expect(screen.queryByText(mentor.pronouns)).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "close" }));
    expect(screen.queryByText(mentor.bio)).toBeNull();
  });

  it("should close the profile with the escape key", () => {
    render(<MentorProfile mentor={mentor} />);
    fireEvent.click(screen.getByRole("button", { name: "Ada Lovelace" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByText(mentor.bio)).toBeNull();
  });

  it("should not be clickable without pronouns or a bio", () => {
    render(<MentorProfile mentor={{ ...mentor, pronouns: "", bio: "" }} />);
    expect(screen.queryByText("Ada Lovelace")).not.toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("should show initials if the photo is missing or fails to load", () => {
    const { container } = render(<MentorProfile mentor={{ ...mentor, profilePhoto: "/missing.jpg" }} />);
    expect(screen.queryByText("AL")).toBeNull();

    fireEvent.error(container.querySelector("img") as HTMLImageElement);
    expect(screen.queryByText("AL")).not.toBeNull();
  });
});

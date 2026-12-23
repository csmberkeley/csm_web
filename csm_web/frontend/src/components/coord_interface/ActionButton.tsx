import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

interface ActionButtonProps {
  courseId: number;
  isStudents: boolean;
  selectedEmails: string[];
}

type CopyStatus = "idle" | "copied" | "failed";

export default function ActionButton({ courseId, isStudents, selectedEmails }: ActionButtonProps) {
  const navigate = useNavigate();
  const [copyStatus, setCopyStatus] = useState<CopyStatus>("idle");

  // return to the default label after a short delay
  useEffect(() => {
    if (copyStatus === "idle") {
      return;
    }
    const timeout = setTimeout(() => setCopyStatus("idle"), 2000);
    return () => clearTimeout(timeout);
  }, [copyStatus]);

  async function copyEmails() {
    try {
      await navigator.clipboard.writeText(selectedEmails.join(", "));
      setCopyStatus("copied");
    } catch {
      setCopyStatus("failed");
    }
  }

  return (
    <>
      <button className="coord-action-btn" onClick={copyEmails} disabled={selectedEmails.length === 0}>
        {copyStatus === "copied" && <div className="checkmark"></div>}
        {copyStatus === "idle" ? "Copy Selected Emails" : copyStatus === "copied" ? "Copied!" : "Copy failed"}
      </button>
      <button
        className="coord-action-btn"
        onClick={() => navigate(`/coord/${courseId}/${isStudents ? "mentors" : "students"}`)}
      >
        {isStudents ? "See Mentors" : "See Students"}
      </button>
    </>
  );
}

import React, { useEffect, useRef, useState } from "react";

import { CoordDropResult, Student, useCoordDropStudentsMutation } from "../../utils/queries/coord";
import Modal from "../Modal";

interface CoordStudentDropperProps {
  courseId: number;
  selectedStudents: Student[];
  onDropped: (students: Student[]) => void;
}

const countStudents = (count: number) => `${count} student${count === 1 ? "" : "s"}`;

interface DropDialogProps {
  children: React.ReactNode;
  onClose: () => void;
}

/**
 * Accessible contents of the modal: takes focus when opened, keeps it inside while open,
 * and returns it when closed.
 */
function DropDialog({ children, onClose }: DropDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    return () => {
      // the button that opened the dialog is gone if every selected student was dropped
      const target = previousFocus?.isConnected ? previousFocus : document.getElementById("search-filter");
      target?.focus();
    };
  }, []);

  function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      onClose();
    } else if (event.key === "Tab") {
      const focusable = event.currentTarget.querySelectorAll<HTMLElement>(
        "button:not(:disabled), input:not(:disabled)"
      );
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (first === undefined) {
        event.preventDefault();
      } else if (event.shiftKey && (active === first || active === event.currentTarget)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
    }
  }

  return (
    <div
      ref={dialogRef}
      className="coord-drop-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="coord-drop-title"
      tabIndex={-1}
      onKeyDown={handleKeyDown}
    >
      {children}
    </div>
  );
}

/**
 * Button and confirmation modal to drop all selected students from their sections.
 */
export default function CoordStudentDropper({ courseId, selectedStudents, onDropped }: CoordStudentDropperProps) {
  // students listed in the modal; fixed when it is opened, so that what was confirmed is what gets dropped
  const [studentsToDrop, setStudentsToDrop] = useState<Student[] | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  // only set if some students could not be dropped
  const [failedResult, setFailedResult] = useState<CoordDropResult | null>(null);
  const dropMutation = useCoordDropStudentsMutation(courseId);

  function openModal() {
    setConfirmed(false);
    setFailedResult(null);
    setStudentsToDrop(selectedStudents);
  }

  function closeModal() {
    if (!dropMutation.isLoading) {
      setStudentsToDrop(null);
    }
  }

  async function handleDrop(event: React.MouseEvent<HTMLButtonElement>) {
    if (studentsToDrop === null) {
      return;
    }
    // the button is about to be disabled, which would otherwise move focus out of the dialog
    event.currentTarget.closest<HTMLElement>("[role=dialog]")?.focus();
    const result = await dropMutation.mutateAsync(studentsToDrop);
    onDropped(result.dropped);
    if (result.failed.length > 0) {
      setFailedResult(result);
    } else {
      setStudentsToDrop(null);
    }
  }

  function renderConfirmation(students: Student[]) {
    return (
      <>
        <h2 id="coord-drop-title">Drop {countStudents(students.length)}?</h2>
        <ul className="coord-drop-list">
          {students.map(student => (
            <li key={student.id}>
              <strong>{student.name}</strong>
              <span>{student.email}</span>
              <span>
                Mentor: {student.mentorName}
                {student.dayTime && ` · Section: ${student.dayTime}`}
              </span>
            </li>
          ))}
        </ul>
        <p>
          {students.length === 1 ? "This student is" : "These students are"} also removed from all waitlists in this
          course. If a section has a waitlist, the next student on it is enrolled automatically.
        </p>
        <label className="coord-drop-confirmation">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={event => setConfirmed(event.target.checked)}
            disabled={dropMutation.isLoading}
          />
          I want to drop{" "}
          {students.length === 1 ? "this student from their section" : "these students from their sections"}.
        </label>
        <div className="coord-drop-actions">
          <button className="coord-action-btn" onClick={closeModal} disabled={dropMutation.isLoading}>
            Cancel
          </button>
          <button className="danger-btn" onClick={handleDrop} disabled={!confirmed || dropMutation.isLoading}>
            {dropMutation.isLoading ? "Dropping..." : `Drop ${countStudents(students.length)}`}
          </button>
        </div>
      </>
    );
  }

  function renderFailures({ dropped, failed }: CoordDropResult) {
    return (
      <>
        <h2 id="coord-drop-title">Could not drop {countStudents(failed.length)}</h2>
        {dropped.length > 0 && <p>{countStudents(dropped.length)} dropped successfully.</p>}
        <ul className="coord-drop-list" role="alert">
          {failed.map(({ student, reason }) => (
            <li key={student.id}>
              <strong>{student.name}</strong>
              <span>{student.email}</span>
              <span>{reason}</span>
            </li>
          ))}
        </ul>
        <p>Check the updated list before trying again.</p>
        <div className="coord-drop-actions">
          <button className="coord-action-btn" onClick={closeModal}>
            Back to list
          </button>
        </div>
      </>
    );
  }

  return (
    <>
      {selectedStudents.length > 0 && (
        <button className="danger-btn" onClick={openModal}>
          Drop {countStudents(selectedStudents.length)}
        </button>
      )}
      {studentsToDrop !== null && (
        <Modal className="coord-drop-modal" closeModal={closeModal}>
          <DropDialog onClose={closeModal}>
            {failedResult !== null ? renderFailures(failedResult) : renderConfirmation(studentsToDrop)}
          </DropDialog>
        </Modal>
      )}
    </>
  );
}

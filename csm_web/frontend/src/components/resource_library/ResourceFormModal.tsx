import React, { useState } from "react";

import { useCreateLibraryResourceMutation, useEditLibraryResourceMutation } from "../../utils/queries/library";
import Modal from "../Modal";
import { KINDS, LibraryResource, ResourceKind, resourceKind } from "./libraryTypes";

const WEEKS = Array.from({ length: 16 }, (_, i) => i + 1);

/**
 * Types offered in the form, per the design. `backendType` is what the API accepts today
 * ("pdf" | "file"); the card infers PNG vs. code vs. link from the link itself.
 */
const FORM_TYPES: { kind: ResourceKind; label: string; backendType: string; placeholder: string }[] = [
  { kind: "pdf", label: "PDF", backendType: "pdf", placeholder: "https://drive.google.com/… or a link ending in .pdf" },
  { kind: "image", label: "PNG", backendType: "file", placeholder: "https://… link to the image" },
  { kind: "link", label: "Link", backendType: "file", placeholder: "https://" },
  { kind: "code", label: "Code", backendType: "file", placeholder: "https://… link to the code file" }
];

interface ResourceFormModalProps {
  courseId: number;
  /** Given when editing; the form starts from its published version. */
  resource?: LibraryResource;
  closeModal: () => void;
  onSubmitted: () => void;
}

/**
 * Add or edit a resource. Both go through review: adding creates a pending resource,
 * editing creates a pending version while the current one stays published.
 */
export const ResourceFormModal = ({
  courseId,
  resource,
  closeModal,
  onSubmitted
}: ResourceFormModalProps): React.ReactElement => {
  const isEdit = resource !== undefined;
  // video has no button of its own; it's added as a Link, so edit it as one
  const initialKind = resource ? resourceKind(resource) : "pdf";
  const initialIndex = Math.max(
    0,
    FORM_TYPES.findIndex(t => t.kind === (initialKind === "video" ? "link" : initialKind))
  );

  const [title, setTitle] = useState(resource?.title ?? "");
  const [description, setDescription] = useState(resource?.description ?? "");
  const [typeIndex, setTypeIndex] = useState(initialIndex);
  const [fileRef, setFileRef] = useState(resource?.fileRef ?? "");
  const [week, setWeek] = useState("");

  const createMutation = useCreateLibraryResourceMutation(courseId);
  const editMutation = useEditLibraryResourceMutation(courseId);
  const mutation = isEdit ? editMutation : createMutation;
  const type = FORM_TYPES[typeIndex];
  const submitLabel = isEdit ? "Submit edit" : "Add resource";
  const canSubmit = title.trim() !== "" && fileRef.trim() !== "" && !mutation.isLoading;

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const fields = {
      title: title.trim(),
      description: description.trim(),
      fileRef: fileRef.trim(),
      resourceType: type.backendType
    };
    if (isEdit) {
      editMutation.mutate({ ...fields, resourceId: resource.id }, { onSuccess: onSubmitted });
    } else {
      createMutation.mutate(
        // week is stored as a tag because LibraryResource has no week field
        { ...fields, course: courseId, tags: week ? [`week ${week}`] : [] },
        { onSuccess: onSubmitted }
      );
    }
  };

  return (
    <Modal closeModal={closeModal} className="library-modal">
      <form onSubmit={handleSubmit}>
        <h2 className="library-modal-title">{isEdit ? "Edit resource" : "Add a resource"}</h2>

        <label className="library-field">
          <span className="library-field-label">Title</span>
          <input
            className="library-input"
            value={title}
            onChange={e => setTitle(e.target.value)}
            placeholder="e.g. Worksheet 5 solutions"
            maxLength={100}
            required
          />
        </label>

        <label className="library-field">
          <span className="library-field-label">Description</span>
          <textarea
            className="library-input"
            value={description}
            onChange={e => setDescription(e.target.value)}
            placeholder="One or two sentences about what's in it"
            maxLength={260}
            rows={3}
          />
        </label>

        <div className="library-field">
          <span className="library-field-label">Type</span>
          <div className="library-type-picker" role="radiogroup" aria-label="Type">
            {FORM_TYPES.map(({ kind, label }, index) => {
              const { Icon } = KINDS[kind];
              return (
                <button
                  key={label}
                  type="button"
                  role="radio"
                  aria-checked={index === typeIndex}
                  className={`library-type-option ${index === typeIndex ? "active" : ""}`}
                  onClick={() => setTypeIndex(index)}
                >
                  <Icon className="icon outline" />
                  {label}
                </button>
              );
            })}
          </div>
          <span className="library-hint">Videos can be added as a Link (YouTube, Google Drive, etc.).</span>
        </div>

        {/* the API stores a link, not an uploaded file, so every type is added by url */}
        <label className="library-field">
          <span className="library-field-label">Link</span>
          <input
            className="library-input"
            type="url"
            value={fileRef}
            onChange={e => setFileRef(e.target.value)}
            placeholder={type.placeholder}
            maxLength={300}
            required
          />
        </label>

        {/* week lives on the resource's tags, not the version, so an edit can't change it */}
        {!isEdit && (
          <label className="library-field">
            <span className="library-field-label">Week</span>
            <select className="library-input" value={week} onChange={e => setWeek(e.target.value)}>
              <option value="">No week</option>
              {WEEKS.map(n => (
                <option key={n} value={n}>
                  Week {n}
                </option>
              ))}
            </select>
          </label>
        )}

        {isEdit && (
          <span className="library-hint">Your changes go live once a coordinator approves them.</span>
        )}

        {mutation.isError && (
          <p className="library-error" role="alert">
            {mutation.error?.message}
          </p>
        )}

        <div className="library-modal-actions">
          <button type="button" className="library-text-btn" onClick={closeModal}>
            Cancel
          </button>
          <button type="submit" className="primary-btn" disabled={!canSubmit}>
            {mutation.isLoading ? "Saving…" : submitLabel}
          </button>
        </div>
      </form>
    </Modal>
  );
};

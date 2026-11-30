import React, { useState } from "react";

import {
  useCreateLibraryResourceMutation,
  useEditLibraryResourceMutation,
  useLibraryTags,
  useUploadLibraryFileMutation
} from "../../utils/queries/library";
import Modal from "../Modal";
import { isUploadedRef, KINDS, LibraryResource, ResourceKind, resourceKind } from "./libraryTypes";

const WEEKS = Array.from({ length: 16 }, (_, i) => i + 1);

/** Matches MAX_UPLOAD_BYTES on the server; checked here too so a big file fails before uploading. */
const MAX_UPLOAD_MB = 10;

/**
 * Types offered in the form, per the design. `backendType` is what the API accepts today
 * ("pdf" | "file"); the card infers PNG vs. code vs. link from the file extension or link.
 * `accept` filters the file picker (the server's UPLOAD_SIGNATURES is the real check);
 * Link has none because it's always a pasted url.
 * There's no Code type: code files can't be checked like PDFs and images, so code is
 * shared as a Link (e.g. to GitHub) and still shows with the Code badge.
 */
const FORM_TYPES: { kind: ResourceKind; label: string; backendType: string; placeholder: string; accept?: string }[] = [
  {
    kind: "pdf",
    label: "PDF",
    backendType: "pdf",
    placeholder: "https://drive.google.com/… or a link ending in .pdf",
    accept: ".pdf"
  },
  {
    kind: "image",
    label: "PNG",
    backendType: "file",
    placeholder: "https://… link to the image",
    accept: ".png,.jpg,.jpeg,.gif"
  },
  { kind: "link", label: "Link", backendType: "file", placeholder: "https://" }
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
  // video and code have no button of their own; they're added as a Link, so edit them as one
  const initialKind = resource ? resourceKind(resource) : "pdf";
  const formKind = initialKind === "video" || initialKind === "code" ? "link" : initialKind;
  const initialIndex = Math.max(
    0,
    FORM_TYPES.findIndex(t => t.kind === formKind)
  );

  const [title, setTitle] = useState(resource?.title ?? "");
  const [description, setDescription] = useState(resource?.description ?? "");
  const [typeIndex, setTypeIndex] = useState(initialIndex);
  // an edit keeps the current uploaded file unless a new one is chosen
  const existingUpload = resource && isUploadedRef(resource.fileRef) ? resource.fileRef : "";
  const [link, setLink] = useState(existingUpload ? "" : resource?.fileRef ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState("");
  // new resources default to uploading; an edit starts the way the resource was added
  const [wantsLink, setWantsLink] = useState(isEdit && !existingUpload);
  const [dragging, setDragging] = useState(false);
  const [week, setWeek] = useState("");
  const [pickedTags, setPickedTags] = useState<string[]>([]);
  const { data: courseTags } = useLibraryTags(courseId);

  const createMutation = useCreateLibraryResourceMutation(courseId);
  const editMutation = useEditLibraryResourceMutation(courseId);
  const uploadMutation = useUploadLibraryFileMutation();
  const mutation = isEdit ? editMutation : createMutation;
  const type = FORM_TYPES[typeIndex];
  // Link is always a pasted url; the other types can be uploaded or linked
  const usingUpload = type.accept !== undefined && !wantsLink;
  const busy = uploadMutation.isLoading || mutation.isLoading;
  const submitLabel = isEdit ? "Submit edit" : "Add resource";
  const hasSource = usingUpload ? file !== null || existingUpload !== "" : link.trim() !== "";
  const canSubmit = title.trim() !== "" && hasSource && !busy;
  const error = fileError || uploadMutation.error?.message || mutation.error?.message;

  const pickFile = (picked: File | undefined) => {
    if (!picked) return;
    if (picked.size > MAX_UPLOAD_MB * 1024 * 1024) {
      setFileError(`Files must be ${MAX_UPLOAD_MB} MB or smaller.`);
      return;
    }
    setFileError("");
    uploadMutation.reset();
    setFile(picked);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    let fileRef = usingUpload ? existingUpload : link.trim();
    if (usingUpload && file) {
      // upload first so the resource is created with the stored file's ref
      try {
        fileRef = await uploadMutation.mutateAsync({ file, course: courseId });
      } catch {
        return; // the error is shown from uploadMutation.error
      }
    }
    const fields = {
      title: title.trim(),
      description: description.trim(),
      fileRef,
      resourceType: type.backendType
    };
    if (isEdit) {
      editMutation.mutate({ ...fields, resourceId: resource.id }, { onSuccess: onSubmitted });
    } else {
      createMutation.mutate(
        // week is stored as a tag because LibraryResource has no week field
        { ...fields, course: courseId, tags: [...(week ? [`week ${week}`] : []), ...pickedTags] },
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
          <span className="library-hint">Add videos and code as a Link (YouTube, Google Drive, GitHub, etc.).</span>
        </div>

        {usingUpload ? (
          <div className="library-field">
            <span className="library-field-label">File</span>
            {/* a label, so clicking anywhere in the zone opens the file picker */}
            <label
              className={`library-dropzone ${dragging ? "dragging" : ""}`}
              onDragOver={e => {
                e.preventDefault(); // allows the drop
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={e => {
                e.preventDefault(); // otherwise the browser opens the file
                setDragging(false);
                pickFile(e.dataTransfer.files[0]);
              }}
            >
              <input
                type="file"
                className="library-dropzone-input"
                accept={type.accept}
                onChange={e => pickFile(e.target.files?.[0])}
              />
              <span className="library-dropzone-text">
                {file?.name ??
                  (existingUpload
                    ? "Keeping the current file. Drop a new one to replace it."
                    : "Drop a file or click to choose")}
              </span>
              <span className="library-hint">Up to {MAX_UPLOAD_MB} MB</span>
            </label>
            <button type="button" className="library-text-btn library-switch" onClick={() => setWantsLink(true)}>
              Paste a link instead
            </button>
          </div>
        ) : (
          <div className="library-field">
            <label className="library-field">
              <span className="library-field-label">Link</span>
              <input
                className="library-input"
                type="url"
                value={link}
                onChange={e => setLink(e.target.value)}
                placeholder={type.placeholder}
                maxLength={300}
                required
              />
            </label>
            {type.accept !== undefined && (
              <button type="button" className="library-text-btn library-switch" onClick={() => setWantsLink(false)}>
                Upload a file instead
              </button>
            )}
          </div>
        )}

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

        {/* topic tags, like week, live on the resource rather than the version, so only on create */}
        {!isEdit && courseTags && courseTags.length > 0 && (
          <div className="library-field">
            <span className="library-field-label">Topics</span>
            <div className="library-tag-picker" role="group" aria-label="Topics">
              {courseTags.map(({ id, name }) => {
                const picked = pickedTags.includes(name);
                return (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={picked}
                    className={`library-chip ${picked ? "active" : ""}`}
                    onClick={() => setPickedTags(picked ? pickedTags.filter(t => t !== name) : [...pickedTags, name])}
                  >
                    {name}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {isEdit && <span className="library-hint">Your changes go live once a coordinator approves them.</span>}

        {error && (
          <p className="library-error" role="alert">
            {error}
          </p>
        )}

        <div className="library-modal-actions">
          <button type="button" className="library-text-btn" onClick={closeModal}>
            Cancel
          </button>
          <button type="submit" className="primary-btn" disabled={!canSubmit}>
            {busy ? (uploadMutation.isLoading ? "Uploading…" : "Saving…") : submitLabel}
          </button>
        </div>
      </form>
    </Modal>
  );
};

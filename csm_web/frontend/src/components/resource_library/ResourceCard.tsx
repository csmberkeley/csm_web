import React from "react";

import {
  extensionOf,
  KINDS,
  LibraryResource,
  MySubmission,
  PendingVersion,
  resourceKind,
  safeHref,
  safeUrl,
  topicTags,
  weekOf
} from "./libraryTypes";

import ExternalLinkIcon from "../../../static/frontend/img/external-link.svg";
import PencilIcon from "../../../static/frontend/img/pencil.svg";
import TrashIcon from "../../../static/frontend/img/trash-alt.svg";

interface ResourceCardProps {
  resource: LibraryResource | PendingVersion | MySubmission;
  /** Shows an Edit button when given; only passed for the uploader and coordinators. */
  onEdit?: () => void;
  /** Shows an Archive button when given; only passed for coordinators. */
  onArchive?: () => void;
  /** Extra buttons before Open, e.g. Approve/Reject in the pending list. */
  actions?: React.ReactNode;
}

/**
 * One row in the library: colored thumbnail, type badge, title, description, meta line,
 * and a button that opens the resource in a new tab.
 */
export const ResourceCard = ({ resource, onEdit, onArchive, actions }: ResourceCardProps): React.ReactElement => {
  const kind = resourceKind(resource);
  const { label, Icon, action } = KINDS[kind];
  // fileUrl, not fileRef: uploaded files are only reachable through a signed link
  const href = safeHref(resource.fileUrl);
  // published resources carry createdAt; pending versions carry the submission timestamp
  const date = "createdAt" in resource ? resource.createdAt : resource.timestamp;

  // e.g. "Week 4 · pythontutor.com · Added by Jamie L. · Oct 6"; parts are skipped when missing
  const meta = [
    weekOf(resource),
    describeSource(resource.fileRef, kind === "link" || kind === "video"),
    // your own submissions have no uploader field: it's you
    "uploader" in resource &&
      resource.uploader &&
      `Added by ${resource.uploader.firstName} ${resource.uploader.lastName.charAt(0)}.`,
    new Date(date).toLocaleDateString(undefined, { month: "short", day: "numeric" })
  ].filter(Boolean);

  return (
    <article className={`library-card library-kind-${kind}`}>
      <div className="library-card-thumb" aria-hidden="true">
        <Icon className="library-card-thumb-icon" />
      </div>
      <div className="library-card-body">
        <span className="library-badge">{label}</span>
        {"versionNumber" in resource && "resourceId" in resource && resource.versionNumber > 1 && (
          // a pending edit rather than a new resource, so reviewers know something is already live
          <span className="library-badge library-badge-edit">Edit · v{resource.versionNumber}</span>
        )}
        <h3 className="library-card-title">{resource.title}</h3>
        {resource.description && <p className="library-card-description">{resource.description}</p>}
        <p className="library-card-meta">{meta.join(" · ")}</p>
        {topicTags(resource).length > 0 && (
          <div className="library-card-tags">
            {topicTags(resource).map(tag => (
              <span key={tag} className="library-tag">
                {tag}
              </span>
            ))}
          </div>
        )}
        {"status" in resource && resource.status === "rejected" && (
          <p className="library-card-feedback">
            <span className="library-status library-status-rejected">Not approved</span>
            {resource.feedback || "No reason given."}
          </p>
        )}
        {"status" in resource && resource.status === "pending" && (
          <span className="library-status library-status-pending">Waiting for review</span>
        )}
      </div>
      <div className="library-card-actions">
        {actions}
        {onArchive && (
          <button
            className="library-icon-btn"
            onClick={onArchive}
            aria-label={`Archive ${resource.title}`}
            title="Archive"
          >
            <TrashIcon className="icon" />
          </button>
        )}
        {onEdit && (
          <button className="library-icon-btn" onClick={onEdit} aria-label={`Edit ${resource.title}`} title="Edit">
            <PencilIcon className="icon" />
          </button>
        )}
        {href && (
          // noopener: these are user-submitted urls, so the new tab must not get a handle on this page
          <a className="library-action-btn" href={href} target="_blank" rel="noopener noreferrer">
            {action}
            <ExternalLinkIcon className="icon outline" />
          </a>
        )}
      </div>
    </article>
  );
};

/** Hostname for links ("pythontutor.com"), file type for files (".py file"). */
function describeSource(fileRef: string, isLink: boolean): string | undefined {
  if (isLink) {
    return safeUrl(fileRef)?.hostname.replace(/^www\./, "");
  }
  const extension = extensionOf(fileRef);
  return extension && `.${extension} file`;
}

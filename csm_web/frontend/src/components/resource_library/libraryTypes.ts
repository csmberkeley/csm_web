/**
 * Types and display config for the resource library.
 */

import React from "react";

import CodeIcon from "../../../static/frontend/img/code.svg";
import FileTextIcon from "../../../static/frontend/img/file-text.svg";
import ImageIcon from "../../../static/frontend/img/image.svg";
import LinkIcon from "../../../static/frontend/img/link.svg";
import PlayIcon from "../../../static/frontend/img/play.svg";

/** Shape of GET /api/library (keys camelCased by the renderer). */
export interface LibraryResource {
  id: number;
  title: string;
  description: string;
  resourceType: string;
  fileRef: string;
  /** What to open: a signed, expiring link for uploaded files, otherwise fileRef. */
  fileUrl: string;
  versionNumber: number;
  tags: string[];
  createdAt: string;
  course: { id: number; name: string; title: string };
  category: { id: number; name: string } | null;
  uploader: { id: number; firstName: string; lastName: string } | null;
}

/** Shape of GET /api/library/pending: a new resource (versionNumber 1) or a proposed edit. */
export interface PendingVersion {
  id: number;
  resourceId: number;
  versionNumber: number;
  title: string;
  description: string;
  fileRef: string;
  /** What to open: a signed, expiring link for uploaded files, otherwise fileRef. */
  fileUrl: string;
  resourceType: string;
  timestamp: string;
  tags: string[];
  uploader: { firstName: string; lastName: string } | null;
}

/** Shape of GET /api/library/mine: one of the user's submissions that isn't live yet. */
export interface MySubmission extends Omit<PendingVersion, "uploader"> {
  status: "pending" | "rejected";
  feedback: string;
}

/** The fields the display helpers below need; all the shapes above have them. */
type Displayable = Pick<LibraryResource, "resourceType" | "fileRef" | "tags">;

/** fileRef of a file uploaded through /library/uploads/, as opposed to a pasted link. */
export const isUploadedRef = (fileRef: string): boolean => fileRef.startsWith("s3:");

export type ResourceKind = "video" | "code" | "pdf" | "link" | "image";

/**
 * Per-kind label, icon and button text. Colors live in resource_library.scss
 * (`.library-kind-<kind>`), so adding a kind is one entry here plus one there.
 */
export const KINDS: Record<ResourceKind, { label: string; Icon: React.FC<{ className?: string }>; action: string }> = {
  video: { label: "Video", Icon: PlayIcon, action: "Watch" },
  code: { label: "Code", Icon: CodeIcon, action: "Open" },
  pdf: { label: "PDF", Icon: FileTextIcon, action: "Open" },
  link: { label: "Link", Icon: LinkIcon, action: "Visit" },
  image: { label: "Image", Icon: ImageIcon, action: "View" }
};

const CODE_EXTENSIONS = ["py", "scm", "sql", "java", "c", "txt"];
const IMAGE_EXTENSIONS = ["png", "jpg", "jpeg"];
const VIDEO_HOSTS = ["youtube.com", "youtu.be", "vimeo.com"];

/** Lowercased extension of a url's path, or "" if it has none. */
export function extensionOf(url: string): string {
  const path = safeUrl(url)?.pathname ?? url;
  const match = path.match(/\.([a-z0-9]+)$/i);
  return match ? match[1].toLowerCase() : "";
}

export function safeUrl(url: string): URL | null {
  try {
    return new URL(url);
  } catch {
    return null;
  }
}

/**
 * Which card style to use for a resource.
 *
 * The backend enum is currently only "pdf" | "file", so for anything else we infer the kind
 * from the file_ref url. Once the backend enum gains these kinds, the first branch takes over
 * and the inference becomes a fallback.
 */
export function resourceKind(resource: Displayable): ResourceKind {
  if (resource.resourceType in KINDS) {
    return resource.resourceType as ResourceKind;
  }
  const extension = extensionOf(resource.fileRef);
  if (extension === "pdf") return "pdf";
  if (IMAGE_EXTENSIONS.includes(extension)) return "image";
  if (CODE_EXTENSIONS.includes(extension)) return "code";
  const host = safeUrl(resource.fileRef)?.hostname.replace(/^www\./, "") ?? "";
  if (VIDEO_HOSTS.includes(host)) return "video";
  return "link";
}

/**
 * The week tag the add form sets, displayed as "Week 4". The model has no week field, and
 * the serializer lowercases tags, so it is stored as "week 4".
 */
/** Shape of GET /api/library/tags: one of a course's coordinator-managed topic tags. */
export interface LibraryTag {
  id: number;
  name: string;
}

/** The resource's topic tags, i.e. everything but its "week N" tag (shown separately). */
export function topicTags(resource: Displayable): string[] {
  return resource.tags.filter(tag => !/^week \d+$/i.test(tag));
}

export function weekOf(resource: Displayable): string | undefined {
  const match = resource.tags.map(tag => /^week (\d+)$/i.exec(tag)).find(Boolean);
  return match ? `Week ${match[1]}` : undefined;
}

/**
 * The resource's link, but only if it's http(s). The server validates this now, but rows
 * created before that check could still hold e.g. a javascript: url.
 */
export function safeHref(fileRef: string): string | undefined {
  const protocol = safeUrl(fileRef)?.protocol;
  return protocol === "http:" || protocol === "https:" ? fileRef : undefined;
}

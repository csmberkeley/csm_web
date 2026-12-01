/**
 * Query hooks regarding the resource library.
 */

import { useMutation, UseMutationResult, useQuery, useQueryClient, UseQueryResult } from "@tanstack/react-query";
import {
  LibraryResource,
  LibraryTag,
  MySubmission,
  PendingVersion
} from "../../components/resource_library/libraryTypes";
import { fetchNormalized, fetchWithMethod, HTTP_METHODS } from "../api";
import { handleError, handlePermissionsError, handleRetry, ServerError } from "./helpers";

/* ===== Queries ===== */

/**
 * Published resources for a course, newest first.
 * Search and type filtering happen client-side: a course has few enough resources that
 * refetching on every keystroke would cost more than it saves.
 */
export const useLibraryResources = (courseId: number | undefined): UseQueryResult<LibraryResource[], ServerError> => {
  const queryResult = useQuery<LibraryResource[], Error>(
    ["library", courseId],
    async () => {
      const response = await fetchNormalized("/library/resources", new URLSearchParams({ course: `${courseId}` }));
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch library resources for course ${courseId}`);
      }
    },
    // wait until a course is selected
    { enabled: courseId !== undefined, retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/**
 * Versions awaiting review. Only coordinators may call this, so `enabled` gates it
 * rather than letting a 403 reach the error page.
 */
export const usePendingVersions = (
  courseId: number | undefined,
  enabled: boolean
): UseQueryResult<PendingVersion[], ServerError> => {
  const queryResult = useQuery<PendingVersion[], Error>(
    ["library", courseId, "pending"],
    async () => {
      const response = await fetchNormalized("/library/pending", new URLSearchParams({ course: `${courseId}` }));
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch pending resources for course ${courseId}`);
      }
    },
    { enabled: enabled && courseId !== undefined, retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/**
 * The user's own submissions that aren't live yet: pending, or rejected in the last 30 days
 * (with the reviewer's feedback).
 */
export const useMySubmissions = (
  courseId: number | undefined,
  enabled: boolean
): UseQueryResult<MySubmission[], ServerError> => {
  const queryResult = useQuery<MySubmission[], Error>(
    ["library", courseId, "mine"],
    async () => {
      const response = await fetchNormalized("/library/mine", new URLSearchParams({ course: `${courseId}` }));
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch your submissions for course ${courseId}`);
      }
    },
    { enabled: enabled && courseId !== undefined, retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/** The course's topic tags (coordinator-managed), alphabetical. Anyone can read them. */
export const useLibraryTags = (courseId: number | undefined): UseQueryResult<LibraryTag[], ServerError> => {
  const queryResult = useQuery<LibraryTag[], Error>(
    ["library", courseId, "tags"],
    async () => {
      const response = await fetchNormalized("/library/tags", new URLSearchParams({ course: `${courseId}` }));
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch tags for course ${courseId}`);
      }
    },
    { enabled: courseId !== undefined, retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/* ===== Mutations ===== */

/**
 * A 400 from a library endpoint: bad user input, shown in the form.
 * Kept separate because the shared handleError/handleRetry would otherwise
 * retry it and then send it to the error page.
 */
export class LibraryInputError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "LibraryInputError";
  }
}

/** Fields shared by creating a resource and editing one. */
export interface ResourceFields {
  title: string;
  description: string;
  fileRef: string;
  resourceType: string;
}

/**
 * Shared POST + error handling for the library mutations. Both the create and the edit
 * endpoint take JSON (keys are snake_cased by the server's camel-case parser).
 */
const useLibraryPost = <T,>(
  courseId: number | undefined,
  endpoint: (data: T) => string,
  failure: string,
  method: string = HTTP_METHODS.POST
): UseMutationResult<void, Error, T> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, Error, T>(
    async (data: T) => {
      const response = await fetchWithMethod(endpoint(data), method, data);
      if (response.ok) {
        return;
      }
      if (response.status === 400) {
        const body = await response.json();
        // DRF returns {field: ["message", ...]} or {error: "message"}
        throw new LibraryInputError(body.error ?? Object.values(body).flat().join(" "));
      }
      handlePermissionsError(response.status);
      throw new ServerError(failure);
    },
    {
      // refreshes both the published list and the pending list (same key prefix)
      onSuccess: () => queryClient.invalidateQueries(["library", courseId]),
      retry: (failureCount, error) => !(error instanceof LibraryInputError) && handleRetry(failureCount, error)
    }
  );

  if (!(mutationResult.error instanceof LibraryInputError)) {
    handleError(mutationResult);
  }
  return mutationResult;
};

/** Submit a new resource; it starts pending until a coordinator approves it. */
export const useCreateLibraryResourceMutation = (courseId: number | undefined) =>
  useLibraryPost<ResourceFields & { course: number; tags: string[] }>(
    courseId,
    () => "/library/resources",
    "Failed to add resource"
  );

/** Propose an edit; creates the next pending version, the published one stays live until approved. */
export const useEditLibraryResourceMutation = (courseId: number | undefined) =>
  useLibraryPost<ResourceFields & { resourceId: number }>(
    courseId,
    ({ resourceId }) => `/library/resources/${resourceId}/versions`,
    "Failed to edit resource"
  );

/**
 * Approve (publishes the version) or reject a pending version. Coordinators only.
 * Feedback is shown to the submitter under "Your submissions".
 */
export const useReviewVersionMutation = (courseId: number | undefined) =>
  useLibraryPost<{ versionId: number; status: "approved" | "rejected"; feedback?: string }>(
    courseId,
    ({ versionId }) => `/library/versions/${versionId}/review`,
    "Failed to review resource"
  );

/** Hide a resource from the library (or restore it with archived: false). Coordinators only. */
export const useArchiveResourceMutation = (courseId: number | undefined) =>
  useLibraryPost<{ resourceId: number; archived: boolean }>(
    courseId,
    ({ resourceId }) => `/library/resources/${resourceId}/archive`,
    "Failed to archive resource"
  );

/**
 * Upload a file to the library's storage and get back the fileRef to submit it with.
 * Nothing is added to the library until that create/edit, so this skips the cache refresh.
 */
export const useUploadLibraryFileMutation = (): UseMutationResult<string, Error, { file: File; course: number }> => {
  const mutationResult = useMutation<string, Error, { file: File; course: number }>(
    async ({ file, course }) => {
      const form = new FormData();
      form.append("file", file);
      form.append("course", `${course}`);
      const response = await fetchWithMethod("/library/uploads", HTTP_METHODS.POST, form, true);
      if (response.ok) {
        return (await response.json()).fileRef;
      }
      if (response.status === 400) {
        const body = await response.json();
        throw new LibraryInputError(body.error ?? Object.values(body).flat().join(" "));
      }
      handlePermissionsError(response.status);
      throw new ServerError("Failed to upload file");
    },
    // a retry would upload the file again
    { retry: false }
  );

  if (!(mutationResult.error instanceof LibraryInputError)) {
    handleError(mutationResult);
  }
  return mutationResult;
};

/** Add a topic tag to the course's list. Coordinators only. */
export const useAddLibraryTagMutation = (courseId: number | undefined) =>
  useLibraryPost<{ course: number; name: string }>(courseId, () => "/library/tags", "Failed to add tag");

/** Delete a topic tag; the server also removes it from the course's resources. Coordinators only. */
export const useDeleteLibraryTagMutation = (courseId: number | undefined) =>
  useLibraryPost<{ tagId: number }>(
    courseId,
    ({ tagId }) => `/library/tags/${tagId}`,
    "Failed to delete tag",
    HTTP_METHODS.DELETE
  );

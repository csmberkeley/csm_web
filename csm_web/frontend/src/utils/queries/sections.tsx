/**
 * Query hooks regarding sections.
 */

import { useMutation, UseMutationResult, useQuery, useQueryClient, UseQueryResult } from "@tanstack/react-query";
import { fetchNormalized, fetchWithMethod, HTTP_METHODS } from "../api";
import { Attendance, RawAttendance, Section, Spacetime, Student } from "../types";
import { handleError, handlePermissionsError, handleRetry, PermissionError, ServerError } from "./helpers";

/* ===== Queries ===== */

/**
 * Hook to get a section with a given id.
 */
export const useSection = (id: number): UseQueryResult<Section, ServerError> => {
  const queryResult = useQuery<Section, Error>(
    ["sections", id],
    async () => {
      if (isNaN(id)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchNormalized(`/sections/${id}`);
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch section ${id}`);
      }
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/**
 * Hook to get the students enrolled in a section.
 *
 * List of students is sorted by name.
 */
export const useSectionStudents = (id: number): UseQueryResult<Student[], ServerError> => {
  const queryResult = useQuery<Student[], Error>(
    ["sections", id, "students"],
    async () => {
      if (isNaN(id)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchNormalized(`/sections/${id}/students`);
      if (response.ok) {
        const students = await response.json();
        // sort students by name before returning
        return students.sort((stu1: Student, stu2: Student) =>
          stu1.name.toLowerCase().localeCompare(stu2.name.toLowerCase())
        );
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch section ${id} students`);
      }
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/**
 * Hook to get the WAITLISTED students for a section.
 *
 * Tries query-param first; if that fails, falls back to /sections/:id/waitlisted.
 * Returns students sorted by name.
 */
export const useSectionWaitlistedStudents = (id: number): UseQueryResult<Student[], ServerError> => {
  const queryResult = useQuery<Student[], Error>(
    ["sections", id, "waitlisted-students"],
    async () => {
      if (isNaN(id)) {
        throw new PermissionError("Invalid section id");
      }

      const resp1 = await fetchNormalized(`/waitlist/${id}/`);
      if (resp1.ok) {
        const students = await resp1.json();
        return students.sort((a: Student, b: Student) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
      }

      // if (resp1.status === 404) {
      //   const resp2 = await fetchNormalized(`/sections/${id}/waitlisted`);
      //   if (resp2.ok) {
      //     const students = await resp2.json();
      //     return students.sort((a: Student, b: Student) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));
      //   }
      //   handlePermissionsError(resp2.status);
      //   throw new ServerError(`Failed to fetch waitlisted students for section ${id}`);
      // }

      handlePermissionsError(resp1.status);
      throw new ServerError(`Failed to fetch waitlisted students for section ${id}`);
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/**
 * Hook to get the attendances for a section.
 */
export const useSectionAttendances = (id: number): UseQueryResult<RawAttendance[], ServerError> => {
  const queryResult = useQuery<RawAttendance[], Error>(
    ["sections", id, "attendance"],
    async () => {
      if (isNaN(id)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchNormalized(`/sections/${id}/attendance`);
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch section ${id} attendances`);
      }
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

export const useStudentAttendances = (studentId: number): UseQueryResult<Attendance[], ServerError> => {
  const queryResult = useQuery<Attendance[], Error>(
    ["students", studentId, "attendance"],
    async () => {
      if (isNaN(studentId)) {
        throw new PermissionError("Invalid student id");
      }
      const response = await fetchNormalized(`/students/${studentId}/attendances`);
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch student ${studentId} attendances`);
      }
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

interface WordOfTheDayResponse {
  id: number; // section occurrence id
  wordOfTheDay: string;
}

export const useWordOfTheDay = (sectionId: number): UseQueryResult<WordOfTheDayResponse[], ServerError> => {
  const queryResult = useQuery<WordOfTheDayResponse[], Error>(
    ["wordoftheday", sectionId],
    async () => {
      if (isNaN(sectionId)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchNormalized(`/sections/${sectionId}/wotd`);
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch section ${sectionId} word of the day`);
      }
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/* ===== Mutations ===== */

export interface UpdateStudentAttendanceBody {
  attendanceId: number;
  studentId: number;
  presence: string;
}
export interface UpdateStudentAttendancesMutationParams {
  attendances: UpdateStudentAttendanceBody[];
}

export const useUpdateStudentAttendancesMutation = (
  sectionId: number
): UseMutationResult<void, ServerError, UpdateStudentAttendancesMutationParams> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, Error, UpdateStudentAttendancesMutationParams>(
    async ({ attendances }: UpdateStudentAttendancesMutationParams) => {
      if (isNaN(sectionId)) {
        throw new PermissionError("Invalid section id");
      }
      const responses = await Promise.all(
        attendances.map(({ attendanceId, studentId, presence }) => {
          if (isNaN(studentId) || isNaN(attendanceId)) {
            throw new PermissionError("Invalid student id");
          }
          return fetchWithMethod(`/students/${studentId}/attendances/`, HTTP_METHODS.PUT, {
            id: attendanceId,
            presence
          });
        })
      );
      // ensure all requests succeeded
      if (responses.every(response => response.ok)) {
        return;
      } else {
        const failedResponses = responses.filter(response => !response.ok);
        failedResponses.map(response => handlePermissionsError(response.status));
        throw new ServerError(`Failed to save attendances for students.`);
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId, "attendance"]);
      },
      retry: handleRetry
    }
  );
  handleError(mutationResult);
  return mutationResult;
};

interface UpdateWordOfTheDayMutationBody {
  sectionOccurrenceId: number;
  wordOfTheDay: string;
}

/**
 * Hook to update the word of the day for mentors.
 *
 * Invalidates any existing query for the word of the day.
 */
export const useUpdateWordOfTheDayMutation = (
  sectionId: number
): UseMutationResult<void, ServerError, UpdateWordOfTheDayMutationBody> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, Error, UpdateWordOfTheDayMutationBody>(
    async (body: UpdateWordOfTheDayMutationBody) => {
      if (isNaN(sectionId)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchWithMethod(`sections/${sectionId}/wotd`, HTTP_METHODS.PUT, body);
      if (response.ok) {
        return;
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to update word of the day for section ${sectionId}`);
      }
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries(["wordoftheday", sectionId]);
      }
    }
  );

  handleError(mutationResult);
  return mutationResult;
};

interface StudentSubmitWordOfTheDayMutationBody {
  attendanceId: number;
  wordOfTheDay: string;
}

interface StudentSubmitWordOfTheDayMutationResponse {
  detail: string;
}

/**
 * Hook to submit the word of the day for students.
 *
 * Invalidates any existing query for the word of the day.
 */
export const useStudentSubmitWordOfTheDayMutation = (
  sectionId: number
): UseMutationResult<void, StudentSubmitWordOfTheDayMutationResponse, StudentSubmitWordOfTheDayMutationBody> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<
    void,
    StudentSubmitWordOfTheDayMutationResponse,
    StudentSubmitWordOfTheDayMutationBody
  >(
    async (body: StudentSubmitWordOfTheDayMutationBody) => {
      if (isNaN(sectionId)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchWithMethod(`sections/${sectionId}/wotd`, HTTP_METHODS.PUT, body);
      if (response.ok) {
        return;
      } else {
        throw await response.json();
      }
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries(["wordoftheday", sectionId]);
      }
    }
  );

  // handle error in component
  return mutationResult;
};

export interface StudentDropMutationBody {
  banned: boolean;
  blacklisted: boolean;
}

/**
 * Hook to drop a student from their section.
 *
 * Invalidates all queries associated with the section.
 */
export const useDropStudentMutation = (
  studentId: number,
  sectionId: number
): UseMutationResult<void, ServerError, StudentDropMutationBody> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, Error, StudentDropMutationBody>(
    async (body: StudentDropMutationBody) => {
      if (isNaN(studentId) || isNaN(sectionId)) {
        throw new PermissionError("Invalid section id");
      }
      const response = await fetchWithMethod(`students/${studentId}/drop`, HTTP_METHODS.PATCH, body);
      if (response.ok) {
        return;
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to drop student ${studentId} from section ${sectionId}`);
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId]);
      },
      retry: handleRetry
    }
  );

  handleError(mutationResult);
  return mutationResult;
};

/**
 * Soft-delete (archive) a section as a coordinator.
 */
export const useDeleteSectionMutation = (sectionId: number): UseMutationResult<void, ServerError, void, unknown> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, ServerError, void, unknown>(
    async () => {
      if (isNaN(sectionId)) {
        throw new PermissionError("Invalid section id");
      }

      const response = await fetchWithMethod(`coord/${sectionId}/section`, HTTP_METHODS.DELETE);
      if (!response.ok) {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to delete section ${sectionId}`);
      }
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries(["sections", sectionId]);
        queryClient.invalidateQueries(["courses"]);
        queryClient.invalidateQueries(["profiles"]);
      },
      retry: handleRetry
    }
  );

  handleError(mutationResult);
  return mutationResult;
};

/**
 * Hook to drop the current user from their section.
 *
 * Invalidates the current user profile query.
 */
export const useDropUserMutation = (studentId: number) => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, Error, void>(
    async () => {
      const response = await fetchWithMethod(`students/${studentId}/drop`, HTTP_METHODS.PATCH);
      if (response.ok) {
        return;
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to drop student ${studentId} from section`);
      }
    },
    {
      onSuccess: () => {
        // invalidate profiles query
        queryClient.invalidateQueries(["profiles"]);
        // no need to invalidate section queries
      },
      retry: handleRetry
    }
  );

  handleError(mutationResult);
  return mutationResult;
};

export interface EnrollUserMutationResponse {
  detail: string;
}

/**
 * Enroll the current user into a given section.
 *
 * On success, returns nothing; on failure, returns the response body.
 *
 * Invalidates all queries associated with the section,
 * along with the current user profile query.
 */
export const useEnrollUserMutation = (sectionId: number): UseMutationResult<void, EnrollUserMutationResponse, void> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, EnrollUserMutationResponse, void>(
    async () => {
      const response = await fetchWithMethod(`sections/${sectionId}/students`, HTTP_METHODS.PUT);
      if (response.ok) {
        return;
      } else {
        throw await response.json();
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId]);
        // refresh enrollment counts on the course section cards
        queryClient.invalidateQueries(["courses"]);
        // invalidate profiles query for the user
        queryClient.invalidateQueries(["profiles"]);
      }
    }
  );

  // handle error in component
  return mutationResult;
};

/**
 * Enroll the current user into a given section's waitlist.
 *
 * On success, returns nothing; on failure, returns the response body.
 *
 * Invalidates all queries associated with the section,
 * along with the current user profile query.
 */
export const useEnrollStudentToWaitlistMutation = (
  sectionId: number
): UseMutationResult<void, EnrollUserMutationResponse, void> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, EnrollUserMutationResponse, void>(
    async () => {
      const response = await fetchWithMethod(`waitlist/${sectionId}/add`, HTTP_METHODS.PUT);
      if (response.ok) {
        return;
      } else {
        throw await response.json();
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId]);
        // refresh enrollment counts on the course section cards
        queryClient.invalidateQueries(["courses"]);
        // invalidate profiles query for the user
        queryClient.invalidateQueries(["profiles"]);
      }
    }
  );

  // handle error in component
  return mutationResult;
};

/**
 * Hook to get the current user's waitlist position for a section.
 *
 * Returns { position: number } where position is 1-indexed rank.
 */
export const useWaitlistPosition = (sectionId: number): UseQueryResult<{ position: number }, ServerError> => {
  const queryResult = useQuery<{ position: number }, Error>(
    ["waitlist", sectionId, "position"],
    async () => {
      const response = await fetchNormalized(`/waitlist/${sectionId}/position`);
      if (response.ok) {
        return await response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to fetch waitlist position for section ${sectionId}`);
      }
    },
    { retry: handleRetry }
  );

  handleError(queryResult);
  return queryResult;
};

/**
 * Hook to drop the current user from a waitlist.
 *
 * Uses the waitlisted student profile ID (associatedProfileId when role is WAITLIST).
 */
export const useDropWaitlistMutation = (waitlistedStudentId: number) => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, ServerError, void>(
    async () => {
      const response = await fetchWithMethod(`waitlist/${waitlistedStudentId}/drop`, HTTP_METHODS.PATCH);
      if (!response.ok) {
        throw new ServerError(`Failed to drop from waitlist`);
      }
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries(["sections"]);
        queryClient.invalidateQueries(["waitlist"]);
        queryClient.invalidateQueries(["profiles"]);
      }
    }
  );

  return mutationResult;
};

interface EnrollStudentMutationRequest {
  emails: Array<{ [email: string]: string }>;
  actions: {
    [action: string]: string;
  };
}

interface EnrollStudentMutationResponse {
  status: number;
  json: {
    errors?: {
      critical?: string;
      capacity?: string;
    };
    progress?: Array<{
      email: string;
      status: string;
      detail?: {
        reason?: string;
        section?: { id: number; mentor: { name: string } };
      };
    }>;
  };
}

function normalizeEnrollError(response: Response, payload: Record<string, unknown>) {
  if (!payload) {
    return { errors: { critical: `Request failed (${response.status}).` } };
  }

  if (payload.detail && !payload.errors && !payload.progress) {
    return { errors: { critical: payload.detail } };
  }

  return payload;
}

/**
 * Enroll a list of students into a given section.
 *
 * On success, returns nothing; on failure, returns the response body.
 * Failure response body contains the JSON response along with the response status.
 *
 * Invalidates all queries associated with the section.
 * This endpoint is used by BOTH coordinators and mentors.
 */
export const useEnrollStudentMutation = (
  sectionId: number
): UseMutationResult<void, EnrollStudentMutationResponse, EnrollStudentMutationRequest> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, EnrollStudentMutationResponse, EnrollStudentMutationRequest>(
    async (body: EnrollStudentMutationRequest) => {
      const response = await fetchWithMethod(`sections/${sectionId}/students`, HTTP_METHODS.PUT, body);
      if (response.ok) {
        return;
      } else {
        let payload = null;
        try {
          payload = await response.json();
        } catch (error) {
          payload = null;
        }
        throw { status: response.status, json: normalizeEnrollError(response, payload) };
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId]);
        // refresh enrollment counts on the course section cards
        queryClient.invalidateQueries(["courses"]);
      }
    }
  );

  // handle error in component
  return mutationResult;
};

/**
 * Enroll a list of waitlisted students into a given section.
 *
 * On success, returns nothing; on failure, returns the response body.
 * Failure response body contains the JSON response along with the response status.
 *
 * Invalidates all queries associated with the section.
 * This endpoint is used by coordinators only.
 */
export const useCoordEnrollStudentToWaitlistMutation = (
  sectionId: number
): UseMutationResult<void, EnrollStudentMutationResponse, EnrollStudentMutationRequest> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, EnrollStudentMutationResponse, EnrollStudentMutationRequest>(
    async (body: EnrollStudentMutationRequest) => {
      const response = await fetchWithMethod(`waitlist/${sectionId}/coordadd`, HTTP_METHODS.PUT, body);
      if (response.ok) {
        return;
      } else {
        let payload = null;
        try {
          payload = await response.json();
        } catch (error) {
          payload = null;
        }
        throw { status: response.status, json: normalizeEnrollError(response, payload) };
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId]);
        // refresh enrollment counts on the course section cards
        queryClient.invalidateQueries(["courses"]);
      }
    }
  );

  // handle error in component
  return mutationResult;
};

export interface SectionCreateMutationBody {
  mentorEmail: string;
  spacetimes: Spacetime[];
  description: string;
  capacity: number;
  courseId: number;
}

/**
 * Hook to create a new section
 */
export const useSectionCreateMutation = (): UseMutationResult<Section, ServerError, SectionCreateMutationBody> => {
  const mutationResult = useMutation<Section, Error, SectionCreateMutationBody>(
    async (body: SectionCreateMutationBody) => {
      const response = await fetchWithMethod(`sections`, HTTP_METHODS.POST, body);
      if (response.ok) {
        return response.json();
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to create section`);
      }
    },
    { retry: handleRetry }
  );

  handleError(mutationResult);
  return mutationResult;
};

export interface SectionUpdateMutationBody {
  capacity: number;
  description: string;
  waitlistCapacity: number;
}

/**
 * Hook to modify a section
 */
export const useSectionUpdateMutation = (
  sectionId: number
): UseMutationResult<void, ServerError, SectionUpdateMutationBody> => {
  const queryClient = useQueryClient();
  const mutationResult = useMutation<void, Error, SectionUpdateMutationBody>(
    async (body: SectionUpdateMutationBody) => {
      const response = await fetchWithMethod(`/sections/${sectionId}/`, HTTP_METHODS.PATCH, body);
      if (response.ok) {
        return;
      } else {
        handlePermissionsError(response.status);
        throw new ServerError(`Failed to create section`);
      }
    },
    {
      onSuccess: () => {
        // invalidate all queries for the section
        queryClient.invalidateQueries(["sections", sectionId]);
      },
      retry: handleRetry
    }
  );

  handleError(mutationResult);
  return mutationResult;
};

/**
 * Query hooks for the coordinator interface.
 */

import { useMutation, UseMutationResult, useQuery, useQueryClient, UseQueryResult } from "@tanstack/react-query";
import { fetchNormalized, fetchWithMethod, HTTP_METHODS } from "../api";
import { handlePermissionsError, handleRetry, PermissionError, ServerError } from "./helpers";

export interface Student {
  id: number;
  name: string;
  email: string;
  numUnexcused: number;
  section: number;
  mentorName: string;
  dayTime: string | null;
}

export interface Mentor {
  id: number;
  name: string;
  email: string;
  numStudents: number;
  section: number;
  family: string;
  dayTime: string | null;
}

const coordQueryKey = (courseId: number, isStudents: boolean) => [
  "coord",
  courseId,
  isStudents ? "students" : "mentors"
];

/**
 * Hook to get all active students or mentors in a course.
 *
 * Errors are left in the query result for the component to display.
 */
export const useCoordData = (courseId: number, isStudents: boolean): UseQueryResult<(Student | Mentor)[], Error> => {
  return useQuery<(Student | Mentor)[], Error>(
    coordQueryKey(courseId, isStudents),
    async () => {
      if (isNaN(courseId)) {
        throw new PermissionError("Invalid course id");
      }
      const response = await fetchNormalized(`/coord/${courseId}/${isStudents ? "students" : "mentors"}`);
      if (response.ok) {
        return await response.json();
      }
      handlePermissionsError(response.status);
      throw new ServerError(`Failed to fetch coord course ${courseId}`);
    },
    {
      retry: handleRetry,
      // rosters change outside of this page, so always refetch when it is opened
      staleTime: 0,
      // but not whenever the window is focused, since rosters can be large
      refetchOnWindowFocus: false
    }
  );
};

export interface CoordDropFailure {
  student: Student;
  reason: string;
}

export interface CoordDropResult {
  dropped: Student[];
  failed: CoordDropFailure[];
}

const dropStudent = async (student: Student): Promise<string | null> => {
  try {
    const response = await fetchWithMethod(`students/${student.id}/drop`, HTTP_METHODS.PATCH, {
      // an earlier drop can move this student to another section from its waitlist;
      // only drop them from the section that was confirmed
      section: student.section,
      banned: false,
      blacklisted: false
    });
    if (response.ok) {
      return null;
    } else if (response.status === 409) {
      return "moved to another section, so they were not dropped";
    } else if (response.status === 403 || response.status === 404) {
      // the backend also responds with a 403 if the student is no longer active
      return "already dropped, or you do not have permission";
    }
    return `server error (${response.status})`;
  } catch {
    return "could not reach the server";
  }
};

/**
 * Hook to drop several students from their sections.
 *
 * Students are dropped one at a time, since each drop can enroll someone from the waitlist.
 * A failed drop does not stop the remaining ones; the result lists what happened to each student.
 */
export const useCoordDropStudentsMutation = (
  courseId: number
): UseMutationResult<CoordDropResult, Error, Student[], unknown> => {
  const queryClient = useQueryClient();
  return useMutation<CoordDropResult, Error, Student[], unknown>(
    async (students: Student[]) => {
      const result: CoordDropResult = { dropped: [], failed: [] };
      for (const student of students) {
        const reason = await dropStudent(student);
        if (reason === null) {
          result.dropped.push(student);
        } else {
          result.failed.push({ student, reason });
        }
      }
      return result;
    },
    {
      onSuccess: ({ dropped }) => {
        // remove the dropped students right away, then refetch
        if (dropped.length > 0) {
          const droppedIds = new Set(dropped.map(student => student.id));
          queryClient.setQueryData<(Student | Mentor)[]>(
            coordQueryKey(courseId, true),
            rows => rows?.filter(row => !droppedIds.has(row.id))
          );
        }
        queryClient.invalidateQueries(["coord", courseId]);
        // enrolling from the waitlist can also change sections other than the students' own
        queryClient.invalidateQueries(["sections"]);
        queryClient.invalidateQueries(["courses"]);
      },
      retry: false,
      // fail right away when offline, rather than dropping students later once reconnected
      networkMode: "always"
    }
  );
};

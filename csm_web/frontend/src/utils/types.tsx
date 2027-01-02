import { DateTime } from "luxon";

export enum Role {
  COORDINATOR = "COORDINATOR",
  MENTOR = "MENTOR",
  STUDENT = "STUDENT",
  WAITLIST = "WAITLIST"
}

export interface Override {
  date: string;
  spacetime: Spacetime;
}

export interface Spacetime {
  dayOfWeek: number;
  duration: number;
  id: number;
  location?: string;
  startTime: string;
  override?: Override;
}

export interface Profile {
  id: number;
  course: string;
  courseTitle: string;
  role: Role;
  sectionId: number;
  courseId: number;
  sectionSpacetimes: Array<Spacetime>;
}

export interface UserInfo {
  id: number;
  firstName: string;
  lastName: string;
  email: string;
  priorityEnrollment?: DateTime;
}

/**
 * Raw type from the query response.
 */
export type RawUserInfo = Omit<UserInfo, "priorityEnrollment"> & {
  priorityEnrollment?: string;
};

/**
 * Raw type of the logged-in user's own info; other endpoints returning users omit these fields.
 */
export type RawUserProfileInfo = RawUserInfo & {
  pronouns: string;
  bio: string;
  profilePhoto: string | null;
  // whether others only see changes once they're approved
  requiresReview: boolean;
  latestChange: ProfileChange | null;
};

/**
 * A change the user submitted to their profile; fields they didn't change are null.
 */
export interface ProfileChange {
  status: "pending" | "approved" | "rejected";
  rejectionReason: string;
  firstName: string | null;
  lastName: string | null;
  pronouns: string | null;
  bio: string | null;
  profilePhoto: string | null;
  photoRemoved: boolean;
}

export interface Section {
  id: number;
  spacetimes: Spacetime[];
  mentor: Mentor;
  capacity: number;
  associatedProfileId: number;
  numStudentsEnrolled: number;
  description: string;
  course: string;
  userRole: Role;
  courseTitle: string;
  courseRestricted: boolean;
  waitlistCapacity: number;
  numStudentsWaitlisted: number;
}

export interface Mentor {
  id: number;
  name: string;
  email: string;
  section: number;
}

export interface Course {
  id: number;
  name: string;
  enrollmentStart: string;
  enrollmentOpen: boolean;
  userCanEnroll: boolean;
  isRestricted: boolean;
  wordOfTheDayLimit: string;
}

export interface Student {
  id: number;
  name: string;
  email: string;
}

export interface WaitlistedStudent {
  id: number;
  name: string;
  email: string;
  position: number;
}

export enum AttendancePresence {
  EX = "EX",
  PR = "PR",
  UN = "UN",
  EMPTY = ""
}

export interface Attendance {
  id: number;
  date: string;
  student: Student;
  presence: AttendancePresence;
  occurrenceId: number;
  wordOfTheDayDeadline: string;
}

export interface RawAttendance {
  id: number;
  date: string;
  section: Section;
  attendances: Array<{
    id: number;
    date: string;
    presence: AttendancePresence;
    studentName: string;
    studentId: number;
    studentEmail: string;
    wordOfTheDayDeadline: string;
  }>;
}

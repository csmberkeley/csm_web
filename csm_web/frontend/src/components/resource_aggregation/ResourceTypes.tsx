import { DateTime } from "luxon";

import { DEFAULT_TIMEZONE } from "../../utils/datetime";

export interface Resource {
  id?: number;
  weekNum: number;
  date: string;
  topics: string;
  worksheets: Worksheet[];
  links: Link[];
}

export interface Worksheet {
  id: number;
  resource: number;
  name: string;
  worksheetFile: string | File;
  solutionFile: string | File;
  /**
   * When the worksheet is published. While editing, this is a local time for a datetime input,
   * or null if the worksheet is not scheduled.
   */
  startTime: string | null;
  /** When the solution is published, or null if it is published with the worksheet. */
  solutionStartTime: string | null;
  deleted?: string[];
}

export type ScheduleField = "startTime" | "solutionStartTime";

/** Format used by datetime-local inputs. */
export const DATETIME_INPUT_FORMAT = "yyyy-MM-dd'T'HH:mm";

/**
 * Parses a publication time, returning null if it is empty or not in the future.
 */
function parseFutureTime(time: string | null): DateTime | null {
  if (!time) return null;
  const datetime = DateTime.fromISO(time, { zone: DEFAULT_TIMEZONE });
  return datetime > DateTime.now() ? datetime : null;
}

/**
 * When the worksheet will be published, or null if it is already published.
 */
export function getWorksheetSchedule(worksheet: Worksheet): DateTime | null {
  return parseFutureTime(worksheet.startTime);
}

/**
 * When the solution will be published, or null if it is already published.
 * A solution is never published before its worksheet.
 */
export function getSolutionSchedule(worksheet: Worksheet): DateTime | null {
  const worksheetTime = getWorksheetSchedule(worksheet);
  const solutionTime = parseFutureTime(worksheet.solutionStartTime);
  if (worksheetTime && solutionTime) {
    return DateTime.max(worksheetTime, solutionTime);
  }
  return solutionTime ?? worksheetTime;
}

/**
 * Checks the times entered in the edit form, returning an error message for each invalid time.
 */
export function getScheduleErrors(worksheet: Worksheet): Partial<Record<ScheduleField, string>> {
  const errors: Partial<Record<ScheduleField, string>> = {};
  for (const field of ["startTime", "solutionStartTime"] as const) {
    const time = worksheet[field];
    if (time !== null && !DateTime.fromISO(time).isValid) {
      errors[field] = "Enter a date and time";
    } else if (time !== null && !parseFutureTime(time)) {
      errors[field] = "Time must be in the future";
    }
  }
  // both times have the same format, so they can be compared directly
  const { startTime, solutionStartTime } = worksheet;
  if (!errors.startTime && !errors.solutionStartTime && startTime && solutionStartTime) {
    if (solutionStartTime < startTime) {
      errors.solutionStartTime = "Solution can't be published before the worksheet";
    }
  }
  return errors;
}

export interface Link {
  id: number;
  resource: number;
  name: string;
  url: string;
  deleted: boolean;
}

export interface FormErrors {
  weekNum: string;
  date: string;
  topics: string;
  existingWorksheets: Map<number, string>;
  newWorksheets: Map<number, string>;
  existingLinks: Map<number, string>;
  newLinks: Map<number, string>;
}

export interface Touched {
  weekNum: boolean;
  date: boolean;
  topics: boolean;
  // set of ids/indices of touched worksheets
  existingWorksheets: Set<number>;
  newWorksheets: Set<number>;
  existingLinks: Set<number>;
  newLinks: Set<number>;
}

/**
 * Creates an empty Resource object.
 *
 * @returns empty Resource object
 */
export function emptyResource(): Resource {
  return {
    weekNum: "" as unknown as number, // to trick typescript in accepting an empty string
    date: "",
    topics: "",
    worksheets: [],
    links: []
  };
}

/**
 * Creates an empty Worksheet object.
 *
 * @returns empty Worksheet object
 */
export function emptyWorksheet(): Worksheet {
  return {
    id: null as unknown as number,
    resource: null as unknown as number,
    name: "",
    worksheetFile: "",
    solutionFile: "",
    startTime: null,
    solutionStartTime: null
  };
}

export function emptyLink(): Link {
  return {
    id: null as unknown as number,
    resource: null as unknown as number,
    name: "",
    url: "",
    deleted: false
  };
}

/**
 * Creates a shallow copy of a worksheet object for editing.
 * Only upcoming publication times are kept, formatted for a datetime input.
 *
 * @param worksheet worksheet object to copy from
 * @returns copy of specified worksheet object
 */
export function copyWorksheet(worksheet: Worksheet): Worksheet {
  return {
    id: worksheet.id,
    resource: worksheet.resource,
    name: worksheet.name,
    worksheetFile: worksheet.worksheetFile,
    solutionFile: worksheet.solutionFile,
    startTime: parseFutureTime(worksheet.startTime)?.toFormat(DATETIME_INPUT_FORMAT) ?? null,
    solutionStartTime: parseFutureTime(worksheet.solutionStartTime)?.toFormat(DATETIME_INPUT_FORMAT) ?? null
  };
}
/**
 * Creates a shallow copy of a link object.
 *
 * @param link link object to copy from
 * @returns copy of specified link object
 */
export function copyLink(link: Link): Link {
  return {
    id: link.id,
    resource: link.resource,
    name: link.name,
    url: link.url,
    deleted: false
  };
}

/**
 * Creates an empty FormErrors object
 *
 * @returns empty FormErrors object
 */
export function emptyFormErrors(): FormErrors {
  return {
    weekNum: "",
    date: "",
    topics: "",
    // mapping of worksheet id/index to error string
    existingWorksheets: new Map(),
    newWorksheets: new Map(),
    existingLinks: new Map(),
    newLinks: new Map()
  };
}

/**
 * Creates an empty Touched object
 *
 * @returns empty Touched object
 */
export function emptyTouched(): Touched {
  return {
    weekNum: false,
    date: false,
    topics: false,
    // set of ids/indices of touched worksheets
    existingWorksheets: new Set(),
    newWorksheets: new Set(),
    existingLinks: new Set(),
    newLinks: new Set()
  };
}

/**
 * Creates a complete Touched object
 *
 * @returns complete Touched object
 */
export function allTouched(): Touched {
  return {
    weekNum: true,
    date: true,
    topics: true,
    // set of ids/indices of touched worksheets
    existingWorksheets: new Set(),
    newWorksheets: new Set(),
    existingLinks: new Set(),
    newLinks: new Set()
  };
}

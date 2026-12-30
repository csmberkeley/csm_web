import { DateTime } from "luxon";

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
  startTime?: string; // publication time; only present on worksheets from the server
  deleted?: string[];
}

/**
 * Whether a worksheet is scheduled to be published in the future.
 */
export function isScheduled(worksheet: Worksheet): boolean {
  return worksheet.startTime !== undefined && DateTime.fromISO(worksheet.startTime) > DateTime.now();
}

export interface PublishOptions {
  publishAt: string | null;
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
    solutionFile: ""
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
 * Creates a shallow copy of a worksheet object.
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
    solutionFile: worksheet.solutionFile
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

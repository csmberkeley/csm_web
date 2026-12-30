import { DateTime } from "luxon";
import React from "react";

import { DEFAULT_LONG_LOCALE_OPTIONS } from "../../utils/datetime";
import { getSolutionSchedule, getWorksheetSchedule, Resource } from "./ResourceTypes";

interface ScheduledWorksheetsProps {
  resources: Resource[];
}

interface ScheduledFile {
  key: string;
  weekNum: number;
  name: string;
  type: "Worksheet" | "Solutions";
  file: string;
  publishAt: DateTime;
}

/**
 * Collects all worksheets and solutions that have not been published yet, soonest first.
 */
function getScheduledFiles(resources: Resource[]): ScheduledFile[] {
  const scheduledFiles: ScheduledFile[] = [];
  for (const { weekNum, worksheets } of resources) {
    for (const worksheet of worksheets) {
      const { id, name } = worksheet;
      const worksheetTime = getWorksheetSchedule(worksheet);
      const solutionTime = getSolutionSchedule(worksheet);
      if (worksheetTime) {
        scheduledFiles.push({
          key: `${id}-worksheet`,
          weekNum,
          name,
          type: "Worksheet",
          file: worksheet.worksheetFile as string,
          publishAt: worksheetTime
        });
      }
      if (worksheet.solutionFile && solutionTime) {
        scheduledFiles.push({
          key: `${id}-solution`,
          weekNum,
          name,
          type: "Solutions",
          file: worksheet.solutionFile as string,
          publishAt: solutionTime
        });
      }
    }
  }
  return scheduledFiles.sort((a, b) => a.publishAt.toMillis() - b.publishAt.toMillis());
}

/**
 * Lists worksheets and solutions that have not been published yet.
 * Only coordinators receive these files from the server.
 */
export const ScheduledWorksheets = ({ resources }: ScheduledWorksheetsProps): React.ReactElement | null => {
  const scheduledFiles = getScheduledFiles(resources);

  if (scheduledFiles.length === 0) {
    return null;
  }

  return (
    <section className="scheduled-worksheets" aria-labelledby="scheduled-worksheets-title">
      <h3 id="scheduled-worksheets-title">Scheduled ({scheduledFiles.length})</h3>
      <p className="scheduled-worksheets-description">Students can&apos;t see these files until they are published.</p>
      <ul>
        {scheduledFiles.map(({ key, weekNum, name, type, file, publishAt }) => (
          <li key={key} className="scheduled-worksheet">
            <div>Week {weekNum}</div>
            <div className="scheduled-worksheet-file">
              {file ? (
                <a href={file} target="_blank" rel="noreferrer">
                  {name}
                </a>
              ) : (
                <span>{name}</span>
              )}{" "}
              ({type})
            </div>
            <time dateTime={publishAt.toISO() ?? undefined}>
              Publishes {publishAt.toLocaleString(DEFAULT_LONG_LOCALE_OPTIONS)}
            </time>
          </li>
        ))}
      </ul>
    </section>
  );
};

export default ScheduledWorksheets;

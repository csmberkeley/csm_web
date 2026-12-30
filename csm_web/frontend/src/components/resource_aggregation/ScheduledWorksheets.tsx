import { DateTime } from "luxon";
import React from "react";

import { DEFAULT_LONG_LOCALE_OPTIONS, DEFAULT_TIMEZONE } from "../../utils/datetime";
import { isScheduled, Resource } from "./ResourceTypes";

interface ScheduledWorksheetsProps {
  resources: Resource[];
}

/**
 * Lists worksheets that have not been published yet, soonest first.
 * Only coordinators receive these worksheets from the server.
 */
export const ScheduledWorksheets = ({ resources }: ScheduledWorksheetsProps): React.ReactElement | null => {
  const scheduled = resources
    .flatMap(resource =>
      resource.worksheets.filter(isScheduled).map(worksheet => ({
        worksheet,
        weekNum: resource.weekNum,
        publishAt: DateTime.fromISO(worksheet.startTime!, { zone: DEFAULT_TIMEZONE })
      }))
    )
    .sort((a, b) => a.publishAt.toMillis() - b.publishAt.toMillis());

  if (scheduled.length === 0) {
    return null;
  }

  return (
    <section className="scheduled-worksheets" aria-labelledby="scheduled-worksheets-title">
      <h3 id="scheduled-worksheets-title">Scheduled ({scheduled.length})</h3>
      <p className="scheduled-worksheets-description">
        Students can&apos;t see these worksheets until they are published.
      </p>
      <ul>
        {scheduled.map(({ worksheet, weekNum, publishAt }) => (
          <li key={worksheet.id} className="scheduled-worksheet">
            <div>Week {weekNum}</div>
            <div className="scheduled-worksheet-files">
              {worksheet.worksheetFile ? (
                <a href={worksheet.worksheetFile as string} target="_blank" rel="noreferrer">
                  {worksheet.name}
                </a>
              ) : (
                <span>{worksheet.name}</span>
              )}
              {worksheet.solutionFile && (
                <a href={worksheet.solutionFile as string} target="_blank" rel="noreferrer">
                  Solutions
                </a>
              )}
            </div>
            <time dateTime={worksheet.startTime}>
              Publishes {publishAt.toLocaleString(DEFAULT_LONG_LOCALE_OPTIONS)}
            </time>
          </li>
        ))}
      </ul>
    </section>
  );
};

export default ScheduledWorksheets;

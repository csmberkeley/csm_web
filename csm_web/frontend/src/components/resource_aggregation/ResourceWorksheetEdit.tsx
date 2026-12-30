import { DateTime } from "luxon";
import React from "react";

import { DEFAULT_TIMEZONE } from "../../utils/datetime";
import { DATETIME_INPUT_FORMAT, getScheduleErrors, ScheduleField, Worksheet } from "./ResourceTypes";

import ExclamationCircle from "../../../static/frontend/img/exclamation-circle.svg";
import Trash from "../../../static/frontend/img/trash-alt.svg";
import Upload from "../../../static/frontend/img/upload.svg";
import Times from "../../../static/frontend/img/x.svg";

interface ResourceFileFieldProps {
  worksheet: Worksheet;
  fileType: "worksheetFile" | "solutionFile";
  onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onDelete: (e: React.MouseEvent<HTMLButtonElement>) => void;
}

/**
 * Helper component for a file field, updating when the user uploads/deletes files.
 */
const ResourceFileField = ({ worksheet, fileType, onChange, onDelete }: ResourceFileFieldProps) => {
  const isDeleted = worksheet.deleted && worksheet.deleted.includes(fileType);
  let uploadLabel = "Upload File";
  if (worksheet[fileType] && !isDeleted) {
    if (typeof worksheet[fileType] === "string") {
      // already uploaded to S3; parse filename/type from URL
      uploadLabel = (worksheet[fileType] as string).split("#").shift()!.split("?").shift()!.split("/").pop()!;
    } else {
      // newly uplaoded; name is in File object
      uploadLabel = (worksheet[fileType] as File).name;
    }
  }
  return (
    <div className="resource-worksheet-edit-file">
      <label className="file-upload">
        <input type="file" onChange={onChange} />
        <Upload className="icon upload-icon" />
        <span className="file-upload-label">{uploadLabel}</span>
      </label>
      {worksheet[fileType] && !isDeleted && (
        <button onClick={onDelete} className="clear-file">
          <Times className="icon" />
        </button>
      )}
    </div>
  );
};

/**
 * The next quarter hour, used as the initial time when scheduling a file.
 */
function getNextQuarterHour(): string {
  const now = DateTime.now().setZone(DEFAULT_TIMEZONE).startOf("minute");
  return now.plus({ minutes: 15 - (now.minute % 15) }).toFormat(DATETIME_INPUT_FORMAT);
}

type PublishOption = "now" | "later" | "solutionLater" | "separate";

function getPublishOption({ startTime, solutionStartTime }: Worksheet): PublishOption {
  if (startTime !== null) {
    return solutionStartTime !== null ? "separate" : "later";
  }
  return solutionStartTime !== null ? "solutionLater" : "now";
}

interface ResourceScheduleTimeProps {
  label: string;
  time: string;
  error?: string;
  onChange: (time: string) => void;
}

/**
 * Helper component for the date and time that a file is published.
 */
const ResourceScheduleTime = ({ label, time, error, onChange }: ResourceScheduleTimeProps) => (
  <div>
    <label>
      {label} (Pacific Time)
      <input
        className="form-input resource-schedule-input"
        type="datetime-local"
        value={time}
        onChange={e => onChange(e.target.value)}
      />
    </label>
    {error && (
      <div className="resource-validation-error" role="alert">
        <ExclamationCircle className="icon" />
        {error}
      </div>
    )}
  </div>
);

interface ResourceScheduleProps {
  worksheet: Worksheet;
  hasSolution: boolean;
  onChange: (field: ScheduleField, time: string | null) => void;
}

/**
 * Helper component for choosing when a worksheet and its solution are published.
 */
const ResourceSchedule = ({ worksheet, hasSolution, onChange }: ResourceScheduleProps) => {
  const { startTime, solutionStartTime } = worksheet;
  const errors = getScheduleErrors(worksheet);

  function handleOptionChange(option: PublishOption) {
    // keep times that were already entered
    const newStartTime = startTime || (option === "later" && solutionStartTime) || getNextQuarterHour();
    const newSolutionTime = solutionStartTime || (option === "separate" ? newStartTime : startTime || newStartTime);
    onChange("startTime", option === "later" || option === "separate" ? newStartTime : null);
    onChange("solutionStartTime", option === "solutionLater" || option === "separate" ? newSolutionTime : null);
  }

  return (
    <div className="resource-schedule">
      <label>
        Publish
        <select
          className="form-select resource-schedule-input"
          value={getPublishOption(worksheet)}
          onChange={e => handleOptionChange(e.target.value as PublishOption)}
        >
          <option value="now">Now</option>
          <option value="later">Later</option>
          {hasSolution && (
            <>
              <option value="solutionLater">Worksheet now, solution later</option>
              <option value="separate">Worksheet and solution at different times</option>
            </>
          )}
        </select>
      </label>
      {startTime !== null && (
        <ResourceScheduleTime
          label={solutionStartTime !== null ? "Worksheet" : "Date and time"}
          time={startTime}
          error={errors.startTime}
          onChange={time => onChange("startTime", time)}
        />
      )}
      {solutionStartTime !== null && (
        <ResourceScheduleTime
          label="Solution"
          time={solutionStartTime}
          error={errors.solutionStartTime}
          onChange={time => onChange("solutionStartTime", time)}
        />
      )}
    </div>
  );
};

interface ResourceWorksheetEditProps {
  worksheet: Worksheet;
  onChange: (
    e: React.ChangeEvent<HTMLInputElement>,
    worksheetId: number,
    field: "worksheetFile" | "solutionFile" | "name",
    getFile?: boolean
  ) => void;
  onDelete: (worksheetId: number) => void;
  onDeleteFile: (worksheetId: number, field: "worksheetFile" | "solutionFile") => void;
  onScheduleChange: (worksheetId: number, field: ScheduleField, time: string | null) => void;
  onBlur: () => void;
  formErrorsMap: Map<number, string>;
  index: number;
}

const ResourceWorksheetEdit = ({
  worksheet,
  onChange,
  onDelete,
  onDeleteFile,
  onScheduleChange,
  onBlur,
  formErrorsMap,
  index
}: ResourceWorksheetEditProps): React.ReactElement => {
  const currentId = index == undefined ? worksheet.id : index;
  const hasSolution = Boolean(worksheet.solutionFile) && !worksheet.deleted?.includes("solutionFile");
  return (
    <div className="resource-worksheet">
      <div className="resource-worksheet-edit-item">
        <input
          className="form-input"
          type="text"
          defaultValue={worksheet.name}
          placeholder="Worksheet Name"
          onChange={e => onChange(e, currentId, "name")}
          onBlur={() => onBlur()}
        />
        <div className="resource-validation-error">
          {formErrorsMap.get(currentId) && <ExclamationCircle className="icon" />}
          {formErrorsMap.get(currentId)}
        </div>
      </div>
      <ResourceFileField
        worksheet={worksheet}
        fileType="worksheetFile"
        onChange={e => onChange(e, currentId, "worksheetFile", true)}
        onDelete={() => onDeleteFile(currentId, "worksheetFile")}
      />
      <ResourceFileField
        worksheet={worksheet}
        fileType="solutionFile"
        onChange={e => onChange(e, currentId, "solutionFile", true)}
        onDelete={() => onDeleteFile(currentId, "solutionFile")}
      />
      <button onClick={() => onDelete(currentId)} className="delete-worksheet">
        <Trash className="icon" />
      </button>
      <ResourceSchedule
        worksheet={worksheet}
        hasSolution={hasSolution}
        onChange={(field, time) => onScheduleChange(currentId, field, time)}
      />
    </div>
  );
};

ResourceWorksheetEdit.defaultProps = {
  index: undefined
};

export default ResourceWorksheetEdit;

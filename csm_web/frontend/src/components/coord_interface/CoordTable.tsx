import React, { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { Mentor, Student, useCoordData } from "../../utils/queries/coord";
import { PermissionError } from "../../utils/queries/helpers";
import LoadingSpinner from "../LoadingSpinner";
import ActionButton from "./ActionButton";
import { CheckBox } from "./CheckBox";
import CoordStudentDropper from "./CoordStudentDropper";
import DropBox from "./DropBox";
import { SearchBar } from "./SearchBar";

import BackIcon from "../../../static/frontend/img/angle-left-solid.svg";

import "../../css/coord_interface.scss";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const ABSENCES = ["0", "1", "2", "3+"];

interface Filters {
  day: string | null;
  absences: string | null;
  family: string | null;
  sectionSize: string | null;
}

const NO_FILTERS: Filters = { day: null, absences: null, family: null, sectionSize: null };

/**
 * Whether a count matches a filter: either an exact number, or a lower bound like "3+".
 */
const matchesCount = (count: number, filter: string) =>
  filter.endsWith("+") ? count >= parseInt(filter) : count === parseInt(filter);

const matchesFilters = (row: Student | Mentor, search: string, filters: Filters) => {
  const { day, absences, family, sectionSize } = filters;
  return (
    (row.name.toLowerCase().includes(search) || row.email.toLowerCase().includes(search)) &&
    (day === null || (row.dayTime ?? "").startsWith(day)) &&
    (absences === null || matchesCount((row as Student).numUnexcused, absences)) &&
    (family === null || (row as Mentor).family === family) &&
    (sectionSize === null || matchesCount((row as Mentor).numStudents, sectionSize))
  );
};

/**
 * Coordinator view of all students or mentors in a course, depending on the URL.
 */
export default function CoordTable() {
  const courseId = Number(useParams().id);
  const isStudents = /\/students\/?$/.test(useLocation().pathname);
  // the key resets the search, filters, and selection when switching between lists
  return <CoordTableContent key={`${courseId}-${isStudents}`} courseId={courseId} isStudents={isStudents} />;
}

interface CoordTableContentProps {
  courseId: number;
  isStudents: boolean;
}

function CoordTableContent({ courseId, isStudents }: CoordTableContentProps) {
  const navigate = useNavigate();
  const { data, error, isFetching, refetch } = useCoordData(courseId, isStudents);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<number>>(new Set());

  const rows = data ?? [];
  const visibleRows = rows.filter(row => matchesFilters(row, search.trim().toLowerCase(), filters));
  // the selection is kept while searching, so it can include rows that are not currently visible
  const selectedRows = rows.filter(row => selectedIds.has(row.id));
  const numVisibleSelected = visibleRows.filter(row => selectedIds.has(row.id)).length;
  const numHiddenSelected = selectedRows.length - numVisibleSelected;
  const allVisibleSelected = visibleRows.length > 0 && numVisibleSelected === visibleRows.length;

  const families = isStudents
    ? []
    : [...new Set(rows.map(row => (row as Mentor).family))].filter(family => family).sort();
  const sectionSizes = isStudents
    ? []
    : [...new Set(rows.map(row => (row as Mentor).numStudents))].sort((a, b) => a - b).map(String);

  function setFilter(name: keyof Filters, value: string | null) {
    setFilters(prev => ({ ...prev, [name]: value }));
  }

  /** Select or deselect the given rows, leaving the rest of the selection unchanged. */
  function setSelected(ids: number[], selected: boolean) {
    setSelectedIds(prev => {
      const next = new Set(prev);
      ids.forEach(id => (selected ? next.add(id) : next.delete(id)));
      return next;
    });
  }

  const backLink = (
    <Link to={`/courses/${courseId}`} className="coord-back-link">
      <BackIcon className="icon" aria-hidden="true" />
      Back to course
    </Link>
  );

  // also hide a previously loaded list if access to it was lost
  if (error && (!data || error instanceof PermissionError)) {
    return (
      <div className="coord-table">
        {backLink}
        <div className="no-data" role="alert">
          {error instanceof PermissionError
            ? "You do not have permission to view this page."
            : "Something went wrong while loading the list. Please refresh the page to try again."}
        </div>
      </div>
    );
  }

  return (
    <div className="coord-table">
      {backLink}
      <div className="search-container">
        <SearchBar value={search} onChange={setSearch} />
      </div>
      <div id="table-buttons">
        <DropBox name="Day" items={DAYS} value={filters.day} onChange={value => setFilter("day", value)} />
        {isStudents ? (
          <DropBox
            name="Absences"
            items={ABSENCES}
            value={filters.absences}
            onChange={value => setFilter("absences", value)}
          />
        ) : (
          <>
            <DropBox
              name="Family"
              items={families}
              value={filters.family}
              onChange={value => setFilter("family", value)}
            />
            <DropBox
              name="Section Size"
              items={sectionSizes}
              value={filters.sectionSize}
              onChange={value => setFilter("sectionSize", value)}
            />
          </>
        )}
      </div>

      <div id="table-header">
        <div>
          <span className="title">{isStudents ? "Students List" : "Mentors List"}</span>
          {selectedRows.length > 0 && (
            <span className="selection-info">
              {selectedRows.length} selected
              {numHiddenSelected > 0 && ` (${numHiddenSelected} not shown)`}
              <button className="clear-selection" onClick={() => setSelectedIds(new Set())}>
                Clear
              </button>
            </span>
          )}
        </div>
        <div className="action-buttons">
          {isStudents && (
            <CoordStudentDropper
              courseId={courseId}
              selectedStudents={selectedRows as Student[]}
              onDropped={students =>
                setSelected(
                  students.map(student => student.id),
                  false
                )
              }
            />
          )}
          <ActionButton
            courseId={courseId}
            isStudents={isStudents}
            selectedEmails={selectedRows.map(row => row.email)}
          />
        </div>
      </div>

      {error && (
        <div className="stale-data" role="alert">
          The list could not be refreshed and may be out of date.
          <button className="coord-action-btn" onClick={() => refetch()} disabled={isFetching}>
            Try again
          </button>
        </div>
      )}

      <table>
        <thead>
          <tr>
            <th>
              <CheckBox
                id="select-all"
                label="Select all"
                checked={allVisibleSelected}
                indeterminate={numVisibleSelected > 0 && !allVisibleSelected}
                onChange={() =>
                  setSelected(
                    visibleRows.map(row => row.id),
                    !allVisibleSelected
                  )
                }
              />
            </th>
            <th>Name</th>
            <th>Email</th>
            <th>{isStudents ? "Mentor Name" : "Family"}</th>
            <th>Time</th>
            <th>{isStudents ? "Unexcused Absences" : "Section Size"}</th>
          </tr>
        </thead>
        <tbody>
          {visibleRows.length === 0 && (
            <tr>
              <td className="no-data" colSpan={6}>
                {data ? "No data found..." : <LoadingSpinner />}
              </td>
            </tr>
          )}
          {visibleRows.map(row => (
            <tr
              key={row.id}
              className="data-row"
              onDoubleClick={() => navigate(`/sections/${row.section}`)}
              onClick={() => setSelected([row.id], !selectedIds.has(row.id))}
            >
              <td>
                <CheckBox
                  id={`select-${row.id}`}
                  label={`Select ${row.name}`}
                  checked={selectedIds.has(row.id)}
                  onChange={() => setSelected([row.id], !selectedIds.has(row.id))}
                />
              </td>
              <td>{row.name}</td>
              <td>{row.email}</td>
              <td>{isStudents ? (row as Student).mentorName : (row as Mentor).family}</td>
              <td>{row.dayTime}</td>
              <td>{isStudents ? (row as Student).numUnexcused : (row as Mentor).numStudents}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

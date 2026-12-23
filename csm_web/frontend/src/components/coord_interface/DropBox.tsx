import React from "react";

interface DropBoxProps {
  name: string;
  items: string[];
  /** Currently selected item, or null if the filter is not in use. */
  value: string | null;
  onChange: (value: string | null) => void;
}

/**
 * Dropdown for a table filter. Clicking on the main button clears the filter.
 */
export default function DropBox({ name, items, value, onChange }: DropBoxProps) {
  return (
    <div className="dropdown">
      <button
        className={`dropbtn ${value !== null ? "using-filter" : ""}`}
        title={value !== null ? `Clear ${name} filter` : undefined}
        onClick={() => onChange(null)}
      >
        {value !== null ? `${name}: ${value}` : name}
        <div></div>
      </button>
      <div className="dropdown-content">
        {items.map(item => (
          <button
            key={item}
            onClick={event => {
              // the dropdown stays open while it has focus
              event.currentTarget.blur();
              onChange(item);
            }}
          >
            {item}
          </button>
        ))}
      </div>
    </div>
  );
}

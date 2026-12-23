import React, { useEffect, useRef } from "react";

interface CheckBoxProps {
  id: string;
  label: string;
  checked: boolean;
  indeterminate?: boolean;
  onChange: () => void;
}

export function CheckBox({ id, label, checked, indeterminate = false, onChange }: CheckBoxProps) {
  const inputRef = useRef<HTMLInputElement>(null);

  // indeterminate can only be set through the DOM
  useEffect(() => {
    if (inputRef.current) {
      inputRef.current.indeterminate = indeterminate;
    }
  }, [indeterminate]);

  return (
    // the table row also toggles on click, so don't let clicks on the checkbox reach it
    <div className="checkbox-wrapper" onClick={e => e.stopPropagation()}>
      <input
        ref={inputRef}
        className="inp-cbx"
        id={id}
        type="checkbox"
        aria-label={label}
        checked={checked}
        onChange={onChange}
      />
      <label className="cbx" htmlFor={id}>
        <span>
          <svg width="12px" height="10px" viewBox="0 0 12 10" aria-hidden="true">
            <polyline points="1.5 6 4.5 9 10.5 1"></polyline>
          </svg>
        </span>
      </label>
    </div>
  );
}

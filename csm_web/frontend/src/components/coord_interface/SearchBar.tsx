import React from "react";

import SearchIcon from "../../../static/frontend/img/search.svg";

interface SearchBarProps {
  value: string;
  onChange: (value: string) => void;
}

export const SearchBar = ({ value, onChange }: SearchBarProps) => {
  return (
    <div className="search-bar search-filter">
      <SearchIcon className="search-icon" />
      <input
        id="search-filter"
        placeholder="Search for Names or Emails..."
        aria-label="Search for names or emails"
        className="search-input"
        type="text"
        value={value}
        onChange={event => onChange(event.target.value)}
      />
    </div>
  );
};

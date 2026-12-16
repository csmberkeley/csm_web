import React from "react";
import { Link, useLocation } from "react-router-dom";

import "../../css/resource_section_tabs.scss";

/**
 * The two sections of the Resources page: the weekly worksheets table and the resource library.
 * Each is its own route (so links and refreshes keep the section); this bar is shown on both.
 */
export const ResourceSectionTabs = (): React.ReactElement => {
  // matched by hand rather than NavLink's `end`: Django redirects to /resources/ (trailing
  // slash), which `end` treats as a different path, so Worksheets would never highlight
  const inLibrary = useLocation().pathname.startsWith("/resources/library");
  const tabClass = (active: boolean) => `resource-section-tab ${active ? "active" : ""}`;
  return (
    <nav className="resource-section-tabs" aria-label="Resources sections">
      <Link to="/resources" className={tabClass(!inLibrary)} aria-current={!inLibrary ? "page" : undefined}>
        Worksheets
      </Link>
      <Link to="/resources/library" className={tabClass(inLibrary)} aria-current={inLibrary ? "page" : undefined}>
        Library
      </Link>
    </nav>
  );
};

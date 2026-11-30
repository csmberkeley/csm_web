import React, { useMemo, useState } from "react";

import { useProfiles, useUserInfo } from "../../utils/queries/base";
import { useCourses } from "../../utils/queries/courses";
import {
  useArchiveResourceMutation,
  useLibraryResources,
  useLibraryTags,
  useMySubmissions,
  usePendingVersions,
  useReviewVersionMutation
} from "../../utils/queries/library";
import { Role } from "../../utils/types";
import { getRoles } from "../../utils/user";
import LoadingSpinner from "../LoadingSpinner";
import { ResourceCard } from "./ResourceCard";
import { ResourceFormModal } from "./ResourceFormModal";
import { ResourceSectionTabs } from "./ResourceSectionTabs";
import { TagManager } from "./TagManager";
import { KINDS, LibraryResource, ResourceKind, resourceKind, topicTags, weekOf } from "./libraryTypes";

import PlusIcon from "../../../static/frontend/img/plus.svg";
import SearchIcon from "../../../static/frontend/img/search.svg";

import scssColors from "../../css/base/colors-export.module.scss";
import "../../css/resource_library.scss";

/** Which form is open: none, add, or edit of a specific resource. */
type FormState = { mode: "closed" } | { mode: "add" } | { mode: "edit"; resource: LibraryResource };

/**
 * Resource library page: course picker, search, type filter chips, the list of cards,
 * and, for coordinators, the queue of submissions and edits awaiting review.
 * Mounted at /resources/library alongside the legacy /resources table.
 */
export const ResourceLibrary = (): React.ReactElement => {
  const { data: courses, isSuccess: coursesLoaded } = useCourses();
  const { data: profiles, isSuccess: profilesLoaded } = useProfiles();
  const { data: userInfo, isSuccess: userInfoLoaded } = useUserInfo();

  // undefined until the user picks one; falls back to the first course below
  const [pickedCourseId, setPickedCourseId] = useState<number>();
  const [search, setSearch] = useState("");
  const [kindFilter, setKindFilter] = useState<ResourceKind | "all">("all");
  // "" means any topic
  const [tagFilter, setTagFilter] = useState("");
  const [managingTags, setManagingTags] = useState(false);
  const [form, setForm] = useState<FormState>({ mode: "closed" });
  const [notice, setNotice] = useState("");

  // library resources can't belong to restricted courses (enforced in models.py)
  const libraryCourses = coursesLoaded ? courses.filter(course => !course.isRestricted) : [];
  const courseId = pickedCourseId ?? libraryCourses[0]?.id;
  const course = libraryCourses.find(c => c.id === courseId);

  const roles = profilesLoaded ? getRoles(profiles) : undefined;
  const isCoordinator = courseId !== undefined && !!roles?.[Role.COORDINATOR].has(courseId);
  // same rule as the create endpoint, so the button only shows for people who can use it
  const canAdd = isCoordinator || (courseId !== undefined && !!roles?.[Role.MENTOR].has(courseId));

  const { data: resources, isSuccess: resourcesLoaded } = useLibraryResources(courseId);
  const { data: pending } = usePendingVersions(courseId, isCoordinator);
  const { data: mine } = useMySubmissions(courseId, canAdd);
  const { data: courseTags } = useLibraryTags(courseId);
  const reviewMutation = useReviewVersionMutation(courseId);
  const archiveMutation = useArchiveResourceMutation(courseId);

  // a coordinator's own pending items are already in the review queue, so only show their rejections
  const mySubmissions = (mine ?? []).filter(s => !isCoordinator || s.status === "rejected");

  const visible = useMemo(() => {
    const query = search.trim().toLowerCase();
    return (resources ?? []).filter(resource => {
      if (kindFilter !== "all" && resourceKind(resource) !== kindFilter) return false;
      if (tagFilter && !resource.tags.includes(tagFilter)) return false;
      // the design's placeholder promises title, topic, or week
      const haystack = [resource.title, resource.description, weekOf(resource) ?? "", ...topicTags(resource)]
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [resources, search, kindFilter, tagFilter]);

  if (!coursesLoaded || !profilesLoaded || !userInfoLoaded) {
    return <LoadingSpinner id="library-spinner" />;
  }

  // mirrors the edit endpoint's permission check
  const canEdit = (resource: LibraryResource) => isCoordinator || resource.uploader?.id === userInfo.id;

  const approve = (versionId: number) =>
    reviewMutation.mutate({ versionId, status: "approved" }, { onSuccess: () => setNotice("Approved and published.") });

  const reject = (versionId: number) => {
    // the reason is shown to the submitter; null means the coordinator clicked Cancel
    const feedback = window.prompt("Reason for rejecting (shown to the submitter, optional):");
    if (feedback === null) return;
    reviewMutation.mutate(
      { versionId, status: "rejected", feedback: feedback.slice(0, 200) },
      { onSuccess: () => setNotice("Rejected.") }
    );
  };

  const archive = (resource: LibraryResource) => {
    if (!window.confirm(`Archive "${resource.title}"? It will be hidden from the library.`)) return;
    archiveMutation.mutate(
      { resourceId: resource.id, archived: true },
      { onSuccess: () => setNotice(`Archived "${resource.title}".`) }
    );
  };

  return (
    <>
      {/* outside .library-page so the bar is full width, same as on the worksheets page */}
      <ResourceSectionTabs />
      <div className="library-page">
        <div className="library-header">
          <div className="library-heading">
            <h2 className="library-title">Resource library</h2>
            <label className="library-course-picker">
              {/* matches the course's color on the home page cards */}
              <span
                className="library-course-dot"
                style={{ backgroundColor: scssColors[course?.name.toLowerCase() ?? ""] ?? "black" }}
              />
              <select
                aria-label="Course"
                value={courseId}
                onChange={e => {
                  setPickedCourseId(Number(e.target.value));
                  setNotice("");
                  setTagFilter("");
                }}
              >
                {libraryCourses.map(c => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="library-header-actions">
            {isCoordinator && (
              <button
                className="library-text-btn"
                aria-expanded={managingTags}
                onClick={() => setManagingTags(!managingTags)}
              >
                {managingTags ? "Done with tags" : "Manage tags"}
              </button>
            )}
            {canAdd && (
              <button className="primary-btn" onClick={() => setForm({ mode: "add" })}>
                <PlusIcon className="icon" />
                Add Resource
              </button>
            )}
          </div>
        </div>

        {isCoordinator && managingTags && courseId !== undefined && (
          <TagManager courseId={courseId} tags={courseTags ?? []} />
        )}

        {notice && (
          <p className="library-notice" role="status">
            {notice}
          </p>
        )}

        {isCoordinator && pending && pending.length > 0 && (
          <section className="library-pending" aria-labelledby="library-pending-title">
            <h3 id="library-pending-title" className="library-section-title">
              Pending review ({pending.length})
            </h3>
            <div className="library-list">
              {pending.map(version => (
                <ResourceCard
                  key={version.id}
                  resource={version}
                  actions={
                    <>
                      <button
                        className="library-reject-btn"
                        disabled={reviewMutation.isLoading}
                        onClick={() => reject(version.id)}
                      >
                        Reject
                      </button>
                      <button
                        className="library-approve-btn"
                        disabled={reviewMutation.isLoading}
                        onClick={() => approve(version.id)}
                      >
                        Approve
                      </button>
                    </>
                  }
                />
              ))}
            </div>
          </section>
        )}

        {mySubmissions.length > 0 && (
          <section className="library-pending" aria-labelledby="library-mine-title">
            <h3 id="library-mine-title" className="library-section-title">
              Your submissions ({mySubmissions.length})
            </h3>
            <div className="library-list">
              {mySubmissions.map(submission => (
                <ResourceCard key={submission.id} resource={submission} />
              ))}
            </div>
          </section>
        )}

        <div className="library-controls">
          <label className="library-search">
            <SearchIcon className="icon" />
            <input
              type="search"
              aria-label="Search resources"
              placeholder="Search by title, topic, or week"
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
          </label>
          {courseTags && courseTags.length > 0 && (
            <select
              className="library-tag-filter"
              aria-label="Filter by topic"
              value={tagFilter}
              onChange={e => setTagFilter(e.target.value)}
            >
              <option value="">All topics</option>
              {courseTags.map(tag => (
                <option key={tag.id} value={tag.name}>
                  {tag.name}
                </option>
              ))}
            </select>
          )}
          <div className="library-chips" role="group" aria-label="Filter by type">
            {(["all", ...Object.keys(KINDS)] as (ResourceKind | "all")[]).map(kind => (
              <button
                key={kind}
                className={`library-chip ${kindFilter === kind ? "active" : ""}`}
                aria-pressed={kindFilter === kind}
                onClick={() => setKindFilter(kind)}
              >
                {kind === "all" ? "All" : KINDS[kind].label}
              </button>
            ))}
          </div>
        </div>

        {!resourcesLoaded ? (
          <LoadingSpinner />
        ) : (
          <>
            <p className="library-count">
              {visible.length} {visible.length === 1 ? "resource" : "resources"} · sorted by newest
            </p>
            {visible.length === 0 ? (
              <p className="library-empty">
                {resources.length === 0 ? "No resources for this course yet." : "No resources match your search."}
              </p>
            ) : (
              <div className="library-list">
                {visible.map(resource => (
                  <ResourceCard
                    key={resource.id}
                    resource={resource}
                    onEdit={canEdit(resource) ? () => setForm({ mode: "edit", resource }) : undefined}
                    onArchive={isCoordinator ? () => archive(resource) : undefined}
                  />
                ))}
              </div>
            )}
          </>
        )}

        {form.mode !== "closed" && courseId !== undefined && (
          <ResourceFormModal
            courseId={courseId}
            resource={form.mode === "edit" ? form.resource : undefined}
            closeModal={() => setForm({ mode: "closed" })}
            onSubmitted={() => {
              setForm({ mode: "closed" });
              // coordinators see their own submission land in the pending list right above
              setNotice(
                isCoordinator
                  ? "Submitted. Approve it under Pending review to publish it."
                  : "Submitted for review. It will appear here once a coordinator approves it."
              );
            }}
          />
        )}
      </div>
    </>
  );
};

export default ResourceLibrary;

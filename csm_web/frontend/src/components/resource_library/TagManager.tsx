import React, { useState } from "react";

import { useAddLibraryTagMutation, useDeleteLibraryTagMutation } from "../../utils/queries/library";
import { LibraryTag } from "./libraryTypes";

interface TagManagerProps {
  courseId: number;
  tags: LibraryTag[];
}

/**
 * Coordinators' editor for the course's topic tags: the list mentors pick from when adding
 * a resource. Shown only to coordinators; the server enforces that too.
 */
export const TagManager = ({ courseId, tags }: TagManagerProps): React.ReactElement => {
  const [name, setName] = useState("");
  const addMutation = useAddLibraryTagMutation(courseId);
  const deleteMutation = useDeleteLibraryTagMutation(courseId);
  const error = addMutation.error?.message ?? deleteMutation.error?.message;

  const add = (event: React.FormEvent) => {
    event.preventDefault();
    addMutation.mutate({ course: courseId, name: name.trim() }, { onSuccess: () => setName("") });
  };

  const remove = (tag: LibraryTag) => {
    // deleting also strips the tag from every resource that has it, so confirm first
    if (!window.confirm(`Delete the "${tag.name}" tag? It will be removed from every resource that has it.`)) return;
    deleteMutation.mutate({ tagId: tag.id });
  };

  return (
    <section className="library-tag-manager" aria-labelledby="library-tags-title">
      <h3 id="library-tags-title" className="library-section-title">
        Course tags
      </h3>
      <p className="library-hint">Mentors choose from these when they add a resource.</p>
      <div className="library-tag-picker">
        {tags.length === 0 && <span className="library-hint">No tags yet.</span>}
        {tags.map(tag => (
          <span key={tag.id} className="library-tag">
            {tag.name}
            <button
              type="button"
              className="library-tag-remove"
              aria-label={`Delete tag ${tag.name}`}
              disabled={deleteMutation.isLoading}
              onClick={() => remove(tag)}
            >
              ×
            </button>
          </span>
        ))}
      </div>
      <form className="library-tag-add" onSubmit={add}>
        <input
          className="library-input"
          aria-label="New tag"
          placeholder="e.g. recursion"
          value={name}
          onChange={e => setName(e.target.value)}
          // matches LibraryTag.name's max_length
          maxLength={20}
        />
        <button type="submit" className="primary-btn" disabled={name.trim() === "" || addMutation.isLoading}>
          Add tag
        </button>
      </form>
      {error && (
        <p className="library-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
};

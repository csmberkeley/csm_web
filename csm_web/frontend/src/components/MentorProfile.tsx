import React, { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { getInitials } from "../utils/initials";
import { SectionMentor } from "../utils/types";
import Modal from "./Modal";

import "../css/mentor-profile.scss";

interface MentorProfileProps {
  mentor: SectionMentor;
}

/**
 * A mentor's photo and name, which open their profile in a modal.
 *
 * The name is plain text if the mentor has no pronouns or bio to show.
 */
const MentorProfile = ({ mentor }: MentorProfileProps): React.ReactElement => {
  const [showProfile, setShowProfile] = useState(false);

  useEffect(() => {
    if (!showProfile) {
      return;
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setShowProfile(false);
      }
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [showProfile]);

  const photoAndName = (
    <>
      <MentorAvatar mentor={mentor} />
      <span className="mentor-profile-label">{mentor.name}</span>
    </>
  );

  if (!mentor.pronouns && !mentor.bio) {
    return <span className="mentor-profile">{photoAndName}</span>;
  }

  return (
    <>
      <button type="button" className="mentor-profile mentor-profile-btn" onClick={() => setShowProfile(true)}>
        {photoAndName}
      </button>
      {showProfile &&
        // rendered outside the card, so the card's text and icon styles don't apply to the modal
        createPortal(
          <Modal className="mentor-profile-modal" closeModal={() => setShowProfile(false)}>
            <MentorAvatar mentor={mentor} />
            <h3 className="mentor-profile-name">{mentor.name}</h3>
            {mentor.pronouns && <p className="mentor-profile-pronouns">{mentor.pronouns}</p>}
            {mentor.bio && <p className="mentor-profile-bio">{mentor.bio}</p>}
          </Modal>,
          document.body
        )}
    </>
  );
};

/**
 * A mentor's photo, or their initials if they have none or it fails to load.
 */
const MentorAvatar = ({ mentor }: MentorProfileProps): React.ReactElement => {
  const [brokenPhotoUrl, setBrokenPhotoUrl] = useState<string | null>(null);

  if (mentor.profilePhoto && mentor.profilePhoto !== brokenPhotoUrl) {
    return (
      <img
        className="mentor-avatar"
        src={mentor.profilePhoto}
        alt=""
        onError={() => setBrokenPhotoUrl(mentor.profilePhoto)}
      />
    );
  }
  return (
    <span className="mentor-avatar mentor-avatar-empty" aria-hidden="true">
      <span className="mentor-avatar-initials">{getInitials(mentor.name)}</span>
    </span>
  );
};

export default MentorProfile;

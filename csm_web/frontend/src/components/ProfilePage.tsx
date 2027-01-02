import React, { useEffect, useRef, useState } from "react";
import {
  useUserInfo,
  useUserInfoUpdateMutation,
  useUserPhotoRemoveMutation,
  useUserPhotoUploadMutation
} from "../utils/queries/base";
import useUnsavedChangesWarning from "../utils/useUnsavedChangesWarning";
import Modal from "./Modal";
import PhotoCropper from "./PhotoCropper";

import CameraIcon from "../../static/frontend/img/camera.svg";
import CheckIcon from "../../static/frontend/img/check.svg";

import "../css/profile.scss";

const NAME_MAX = 50;
const PRONOUNS_MAX = 50;
const BIO_MAX = 500;
// limits the chosen photo; only its small crop is uploaded, which the server limits separately
const PHOTO_MAX_MB = 25;
const PHOTO_MAX_BYTES = PHOTO_MAX_MB * 1024 * 1024;
const PHOTO_TYPES = ["image/jpeg", "image/png"];
const PHOTO_EXTENSIONS = [".jpg", ".jpeg", ".jfif", ".png"];

// browsers get a file's type from the OS, which on Windows can be blank or unusual;
// this is only a quick check, since the server verifies the actual image
const isAllowedPhoto = (file: File): boolean => {
  const fileName = file.name.toLowerCase();
  return PHOTO_TYPES.includes(file.type) || PHOTO_EXTENSIONS.some(extension => fileName.endsWith(extension));
};

const ProfilePage = (): React.ReactElement => {
  const { data: userInfo, isSuccess: userInfoLoaded } = useUserInfo();
  const updateUserInfo = useUserInfoUpdateMutation();
  const uploadPhoto = useUserPhotoUploadMutation();
  const removePhoto = useUserPhotoRemoveMutation();

  const [name, setName] = useState("");
  const [pronouns, setPronouns] = useState("");
  const [bio, setBio] = useState("");
  const [photoError, setPhotoError] = useState("");
  const [saveError, setSaveError] = useState("");
  // set when saving without a name, until the user edits it
  const [nameMissing, setNameMissing] = useState(false);
  // photo changes wait for "Save changes"; until then they are only previewed
  const [pendingPhoto, setPendingPhoto] = useState<File | null>(null);
  const [photoRemoved, setPhotoRemoved] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  // a chosen photo waiting to be cropped
  const [cropFile, setCropFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  // a photo that fails to load (e.g. its file is gone) falls back to the initials
  const [brokenPhotoUrl, setBrokenPhotoUrl] = useState<string | null>(null);
  // the save button reads "Changes saved" or "Submitted" after a save, until the user edits again
  const [justSaved, setJustSaved] = useState(false);

  const latestChange = userInfo?.latestChange;
  // edits continue from what's waiting for approval, which others can't see yet
  const pendingChange = latestChange?.status === "pending" ? latestChange : null;
  const savedFirstName = pendingChange?.firstName ?? userInfo?.firstName ?? "";
  const savedLastName = pendingChange?.lastName ?? userInfo?.lastName ?? "";
  const savedName = `${savedFirstName} ${savedLastName}`.trim();
  const savedPronouns = pendingChange?.pronouns ?? userInfo?.pronouns ?? "";
  const savedBio = pendingChange?.bio ?? userInfo?.bio ?? "";
  const savedPhotoUrl = pendingChange?.photoRemoved
    ? null
    : pendingChange?.profilePhoto ?? userInfo?.profilePhoto ?? null;
  const photoUrl = previewUrl ?? (photoRemoved ? null : savedPhotoUrl);
  const isSaving = updateUserInfo.isLoading || uploadPhoto.isLoading || removePhoto.isLoading;

  // fill the form with the logged-in user's saved profile
  useEffect(() => {
    if (userInfoLoaded) {
      setName(savedName);
      setPronouns(savedPronouns);
      setBio(savedBio);
    }
  }, [userInfoLoaded, savedName, savedPronouns, savedBio]);

  // show the chosen photo, and free its preview when it changes or the page closes
  useEffect(() => {
    if (!pendingPhoto) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(pendingPhoto);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [pendingPhoto]);

  // compare what the server would store, since it collapses name spacing and trims the pronouns and bio
  const normalizedName = name.trim().replace(/\s+/g, " ");
  const nameChanged = normalizedName !== savedName.replace(/\s+/g, " ");
  const textChanged = userInfoLoaded && (nameChanged || pronouns.trim() !== savedPronouns || bio.trim() !== savedBio);
  const photoChanged = pendingPhoto !== null || photoRemoved;
  const hasChanges = userInfoLoaded && (textChanged || photoChanged);
  const leaveWarning = useUnsavedChangesWarning(hasChanges || isSaving);

  // any new edit turns the button back into "Save changes" or "Submit for approval"
  useEffect(() => {
    if (hasChanges) setJustSaved(false);
  }, [hasChanges]);

  const handlePhotoChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    // reset so picking the same file again still triggers onChange
    e.target.value = "";
    if (!file) return;

    if (!isAllowedPhoto(file)) {
      setPhotoError("Photo must be a JPG or PNG.");
      return;
    }
    if (file.size > PHOTO_MAX_BYTES) {
      setPhotoError(`Photo must be ${PHOTO_MAX_MB} MB or smaller.`);
      return;
    }
    setPhotoError("");
    setCropFile(file);
  };

  const handleCropConfirm = (cropped: File) => {
    setCropFile(null);
    setPendingPhoto(cropped);
    setPhotoRemoved(false);
  };

  const handleCropError = (message: string) => {
    setCropFile(null);
    setPhotoError(message);
  };

  const handlePhotoRemove = () => {
    setPhotoError("");
    setPendingPhoto(null);
    setPhotoRemoved(savedPhotoUrl !== null);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setPhotoError("");
    setSaveError("");

    if (!normalizedName) {
      setNameMissing(true);
      return;
    }

    // save the photo first, so a rejected file stops the save before anything has changed
    try {
      if (pendingPhoto) {
        await uploadPhoto.mutateAsync(pendingPhoto);
      } else if (photoRemoved) {
        await removePhoto.mutateAsync();
      }
    } catch (error) {
      setPhotoError((error as Error).message);
      return;
    }
    setPendingPhoto(null);
    setPhotoRemoved(false);

    if (!textChanged) {
      setJustSaved(true);
      return;
    }
    // the backend stores first and last name separately, so split after the first word;
    // only when the name was edited, since the split would rewrite a multi-word first name
    const [firstName, ...rest] = normalizedName.split(" ");
    const nameFields = nameChanged ? { firstName, lastName: rest.join(" ") } : {};
    try {
      await updateUserInfo.mutateAsync({ ...nameFields, pronouns, bio });
      setJustSaved(true);
    } catch (error) {
      setSaveError((error as Error).message);
    }
  };

  const openPhotoPicker = () => fileInputRef.current?.click();
  const showSaved = justSaved && !isSaving;

  let saveLabel = userInfo?.requiresReview ? "Submit for approval" : "Save changes";
  if (isSaving) {
    saveLabel = "Saving...";
  } else if (showSaved) {
    saveLabel = pendingChange ? "Submitted" : "Changes saved";
  }

  let unsavedPhotoHint = "";
  if (pendingPhoto) {
    unsavedPhotoHint = "New photo, not saved yet";
  } else if (photoRemoved) {
    unsavedPhotoHint = userInfo?.requiresReview
      ? "Photo will be removed once it is approved"
      : "Photo will be removed when you save";
  }

  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map(word => Array.from(word)[0].toUpperCase())
    .join("");

  return (
    <>
      <form className="profile" onSubmit={handleSave}>
        <div className="profile-header">
          <h2 className="profile-title">Edit Profile</h2>
          <button type="submit" className="primary-btn" disabled={!hasChanges || isSaving}>
            {showSaved && <CheckIcon className="icon" />}
            {saveLabel}
          </button>
        </div>

        {userInfoLoaded && (
          <p className="profile-account">
            Signed in as <strong>{userInfo.email}</strong>
          </p>
        )}

        {pendingChange && (
          <p className="profile-review" role="status">
            <strong>Waiting for approval.</strong> Others won&apos;t see your latest changes until they are approved.
          </p>
        )}
        {latestChange?.status === "rejected" && (
          <p className="profile-review profile-review-rejected" role="status">
            <strong>Your last changes weren&apos;t approved.</strong>{" "}
            {latestChange.rejectionReason && `Reason: ${latestChange.rejectionReason}`}
          </p>
        )}

        {saveError && <span className="profile-error">{saveError}</span>}

        <div className="profile-photo-row">
          <button
            type="button"
            className="profile-avatar-btn"
            aria-label="Change profile photo"
            disabled={isSaving}
            onClick={openPhotoPicker}
          >
            {photoUrl && photoUrl !== brokenPhotoUrl ? (
              <img className="profile-avatar" src={photoUrl} alt="" onError={() => setBrokenPhotoUrl(photoUrl)} />
            ) : (
              <span className="profile-avatar profile-avatar-empty">{initials}</span>
            )}
            <span className="profile-avatar-overlay">
              <CameraIcon className="icon" />
            </span>
          </button>
          <div className="profile-photo-info">
            <span className="form-label">Profile photo</span>
            <span className="profile-hint">JPG or PNG · Max {PHOTO_MAX_MB} MB</span>
            <div className="profile-photo-actions">
              <button type="button" className="primary-btn" disabled={isSaving} onClick={openPhotoPicker}>
                Upload photo
              </button>
              <button
                type="button"
                className="secondary-btn"
                disabled={!photoUrl || isSaving}
                onClick={handlePhotoRemove}
              >
                Remove
              </button>
            </div>
            {unsavedPhotoHint && (
              <span className="profile-unsaved" role="status">
                {unsavedPhotoHint}
              </span>
            )}
            {photoError && <span className="profile-error">{photoError}</span>}
            <input
              ref={fileInputRef}
              type="file"
              accept={[...PHOTO_TYPES, ...PHOTO_EXTENSIONS].join(",")}
              hidden
              onChange={handlePhotoChange}
            />
          </div>
        </div>

        <label className="form-label">
          Name
          <input
            className={`form-input profile-input${nameMissing ? " profile-input-invalid" : ""}`}
            aria-invalid={nameMissing}
            value={name}
            maxLength={NAME_MAX}
            readOnly={isSaving}
            onChange={e => {
              setName(e.target.value);
              setNameMissing(false);
            }}
          />
          <span className="profile-count">
            {name.length}/{NAME_MAX}
          </span>
        </label>

        <label className="form-label">
          Pronouns
          <input
            className="form-input profile-input"
            value={pronouns}
            maxLength={PRONOUNS_MAX}
            readOnly={isSaving}
            onChange={e => setPronouns(e.target.value)}
          />
        </label>

        <label className="form-label">
          Bio
          <textarea
            className="form-input profile-input profile-bio-input"
            placeholder="Tell us a little about yourself..."
            value={bio}
            maxLength={BIO_MAX}
            readOnly={isSaving}
            onChange={e => setBio(e.target.value)}
          />
          {/* only shown once the limit is reached, to explain why typing stops */}
          {bio.length >= BIO_MAX && (
            <span className="profile-count profile-count-limit" role="status">
              {bio.length}/{BIO_MAX}
            </span>
          )}
        </label>
      </form>

      {cropFile && (
        <PhotoCropper
          file={cropFile}
          onCancel={() => setCropFile(null)}
          onConfirm={handleCropConfirm}
          onError={handleCropError}
        />
      )}

      {leaveWarning.showWarning && (
        <Modal closeModal={leaveWarning.stay}>
          <div className="profile-leave">
            <h3 className="profile-dialog-title">Leave without saving?</h3>
            <p className="profile-leave-text">Your changes on this page haven&apos;t been saved.</p>
            <div className="profile-dialog-actions">
              <button type="button" className="secondary-btn" onClick={leaveWarning.stay}>
                Keep editing
              </button>
              <button type="button" className="danger-btn" onClick={leaveWarning.leave}>
                Leave without saving
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
};

export default ProfilePage;

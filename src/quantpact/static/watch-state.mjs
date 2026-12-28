export function canEdit({saving}) {
  return !saving;
}

export function canNavigate({dialogOpen, dirty, saving, requestedRevision, currentRevision}) {
  return !dialogOpen && !dirty && !saving && requestedRevision === currentRevision;
}

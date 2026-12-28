// Native-message smoke adapter. The host supplies a reader bound to the installed
// synthetic sample. A model can select the sample, never a file or image path.
export function nativePreview(
  version: string,
  readSample: () => string,
): string | null {
  return version === 'sample-v1' ? readSample() : null;
}

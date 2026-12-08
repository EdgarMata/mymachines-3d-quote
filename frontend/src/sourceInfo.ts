const REPOSITORY_URL = "https://github.com/EdgarMata/mymachines-3d-quote";
const FULL_COMMIT_SHA = /^[0-9a-f]{40}$/;

export type SourceInfo = {
  sourceUrl: string;
  revisionShort: string | null;
  licenseUrl: string;
  noticesUrl: string;
  bundledLicensesUrl: string;
};

export function resolveSourceInfo(revision?: string): SourceInfo {
  const normalized = (revision ?? "").trim().toLowerCase();
  const pinned = FULL_COMMIT_SHA.test(normalized);
  return {
    sourceUrl: pinned ? `${REPOSITORY_URL}/tree/${normalized}` : REPOSITORY_URL,
    revisionShort: pinned ? normalized.slice(0, 7) : null,
    licenseUrl: "/LICENSE",
    noticesUrl: "/THIRD_PARTY_NOTICES.md",
    bundledLicensesUrl: "/THIRD_PARTY_LICENSES.md",
  };
}

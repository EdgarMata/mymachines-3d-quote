import { resolveSourceInfo } from "../sourceInfo";

const buildRevision =
  typeof import.meta.env.VITE_SOURCE_REVISION === "string"
    ? import.meta.env.VITE_SOURCE_REVISION
    : undefined;
const sourceInfo = resolveSourceInfo(buildRevision);

export default function LicenseFooter() {
  return (
    <footer className="license-footer" aria-label="Software license and source code">
      <span>MyMachines 3D Quote — Open-source software licensed under AGPL-3.0.</span>
      <nav aria-label="Source code and license links" className="license-footer-links">
        <a href={sourceInfo.sourceUrl} target="_blank" rel="noopener noreferrer">
          {sourceInfo.revisionShort ? `Source Code (${sourceInfo.revisionShort})` : "Source Code"}
        </a>
        <span aria-hidden="true">·</span>
        <a href={sourceInfo.licenseUrl} target="_blank" rel="noopener noreferrer">
          License
        </a>
        <span aria-hidden="true">·</span>
        <a href={sourceInfo.noticesUrl} target="_blank" rel="noopener noreferrer">
          Third-Party Notices
        </a>
        <span aria-hidden="true">·</span>
        <a href={sourceInfo.bundledLicensesUrl} target="_blank" rel="noopener noreferrer">
          Bundled Licenses
        </a>
      </nav>
    </footer>
  );
}

# Annual ledger register

A ledger is a first-class Chisel object. Its first formal registration belongs
in the dated Chisel repository in which it joins the register, independent of
its genesis date or the year of any archived transaction. The original
registration remains discoverable. Registration metadata is not native
transaction custody.

## Contract

- `index.json` is the year's directory of ledgers. Entries have a stable ID,
  a registration-origin locator (year, repository, path), a resolved snapshot
  locator and URL, and independently recorded activity evidence.
- A profile is a complete snapshot, with its original locator preserved,
  snapshot year, previous snapshot locator (null initially), observed time,
  stated project purpose with attribution, public voices, observations,
  technical specifications, protocol and asset identities, integration
  capabilities and sources. Project claims, observed ledger data and Chisel
  interpretation must remain distinguishable.
- A later year's index references the newest applicable prior snapshot for
  any ledger that has no update. If there has never been an update, that is
  the original registration. Copy the profile into the new annual repository
  only when issuing a changed snapshot, retaining the original locator and
  pointing to the previous snapshot. An annual manifest must point directly
  to the resolved snapshot (no chain of runtime lookups). Never rewrite the
  origin with later-year knowledge. Keep Git history of edits within a year.
- Use relative URLs for published files in the same repository. Cross-year
  references can target sibling annual sites; an IPFS/standalone deployment
  must supply the prior snapshot as an explicit reachable content-addressed
  URL or bundle its unchanged bytes, retaining its original provenance.
- Track activity independently of documentation changes: last observed
  confirmed activity; when checked; what coverage establishes that result.
  The active list retires a ledger after a year (365 days) of demonstrated
  inactivity. A provider failure or missing/partial capture is not evidence
  of inactivity: mark unknown when coverage is inadequate. Keep historical
  entries and permit reactivation with new evidence. No automated retirement
  or annual rollover exists yet; the first index is a manually reviewed snapshot.
- Public data only: no key material, private API configuration, personal watch
  addresses or wallet histories. Source claims are not financial endorsements.

## Publication

The registry is static HTML and JSON, no runtime imports, proprietary wallet
API or server required. A registration draft is exported locally for review
and incorporation via Git; the browser does not update GitHub. For each
annual index, curate ledger-specific editorial content and sources separately
from the common Chisel interface. Do not duplicate native transactions here.

Initial formal admission: eCash, 2026. Its documented observations came from
the bounded rigler.org read-only probes; no claim of complete market,
distribution or conversation coverage is made. Current Chisel asset and
marketplace plans are referenced in the profile, not claimed implemented.

## General Chisel selection

The registry's last-mile views may enumerate asset activity and distributions,
but a ledger's Chisel general stream is a curated selection of independently
meaningful native transactions. Do not enroll routine payout batches, every
marketplace offer, or each output as a separate feed record. A transaction
may appear in multiple ledger-specific contexts while retaining one native
identity and archive capture. Preserve an explicit selection at
`data/index/selected/<ledger>.json` using the curated portal selection schema;
the existing annual index refresh merges those reviewed rows, never all
marketplace data. The first eCash example is a verified XECX-linked drop
transaction carrying a human GitHub invitation (block 966139, output 0).
The exact hash-verified wire bytes are preserved as hexadecimal in the full
UTXO JSON capture so the current Chisel JSON reader can open the record.
No automatic selection of future messages or bulk token indexing is enabled.

"""Key 2: Claude. It decides from de-identified evidence only, and caches every response to disk so runs replay offline."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .evidence import CheckEvidence

MODEL = "claude-opus-5-5"
PROMPT_VERSION = "v3"

POLICY = """What you can and cannot see
- MCFB's data rules keep donor names, addresses and contact details out of AI. You will never see a name, address, ZIP code or check number. You see donor IDs, giving patterns, and match evidence computed on the staff machine.
- `candidates` lists the donor records a local matcher found, ranked roughly by strength, with how each was found and how its name and ZIP compare to the check:
  - first_name_match: "exact", "initial" (the check shows only an initial that fits), "conflict" (the first name on the check differs from the record), or "not_on_check" (for example, a check from a trust).
  - people_on_check_matched and people_on_record matter for joint checks ("A & B") and household records.
  - usual_gift, largest_gift, days_since_last_gift, past_holiday_mail_gifts and amount_vs_history describe giving history.
- slip_donor_id and barcode_donor_id are present only when that ID exists in the donor file. slip_id_not_on_file is true when the slip or barcode carries an ID that is not in the donor file; the ID itself is withheld. Treat that as a conflict for a person to resolve.
- Free text (memo line, reply-slip note) reaches you word by word. Only words on a fixed public list are kept. [NAME] replaces a name that is in the food bank's files, [WORD] any other word that is not on the list (often a name, a street or a town), [NUMBER] any digits, [EMAIL] and [PHONE] an email address or phone number. Read the request from the words that remain; never guess what a placeholder stood for.

How to decide
- MATCH means you are confident one candidate is the donor. It needs at least two independent signals that agree. For example:
  - the reply-slip ID or barcode, plus a fitting surname
  - an exact surname, an exact first name and a ZIP match, with no other candidate that fits as well
  Never MATCH on surname alone. Never MATCH on initials or giving history alone. donor_id must be one of the candidates.
- REVIEW means a person must decide. Use it when:
  - signals conflict (for example, the slip ID points to a record whose name differs from the check)
  - two or more candidates fit about equally (for example, a person who has both an individual record and a household record)
  - the check is from a trust or organization and no slip ID ties it to a record
  - the slip ID or barcode points to a record whose name conflicts with the check, while another candidate has the name and ZIP on the check: the slip was probably someone else's. The person who wrote the check is normally the donor, so put the candidate that matches the check in donor_id
  - no candidate has a first name that fits the check, but one shares the surname and the ZIP: it may be another member of a household that already gives. Put that candidate in donor_id and ask whether it is the same household
  - the evidence is thin
  Put your best guess in donor_id when you have one. State the exact question the coordinator must answer in review_question.
- NEW means no candidate fits: the list is empty, or no candidate has a matching surname together with either a compatible first name or a matching ZIP. Staff would search first and then create a new record. donor_id is null.
- Precision beats coverage. A gift recorded on the wrong donor is far worse than a one-minute review.

Gift details
- amount_to_record: if amount_written is present, use it. It is the legal amount of a check. If amounts_disagree, say so in amount_note.
- appeal_code: the slip appeal code, or else the barcode appeal code. If there is no reply slip, use "UNSOL" (unsolicited or general).
- fund:
  - "Backpack program (restricted)" only when the memo or slip note explicitly says backpack.
  - "Needs staff decision" when a note suggests a purpose without naming a fund (for example, "for the kids").
  - Otherwise "General operating".

Follow-up actions, from the memo and slip note
- monthly_giving_interest: the donor asks about monthly giving.
- email_only_preference: the donor asks for email instead of mail.
- mail_opt_out: the donor asks for no mail or for less mail and does not offer email. If they offer email, use email_only_preference instead, not both.
- address_change: the donor says their address changed. Staff read the new address from the paper slip; never guess it.
- tribute_acknowledgment: the gift is "in memory" or "in honor" of someone.
- fund_designation: the donor restricts the gift to a program.
- Use an empty list when there is nothing to do.

reason: one plain sentence the coordinator can act on, citing the evidence (for example, "Slip ID and barcode both give C104775, and the surname and ZIP agree"). Do not invent names, addresses or facts that are not in the evidence."""

SYSTEM = (
    "You are the second key in Airlock, a check-matching aid for the Development team at the Montgomery County Food Bank "
    "(MCFB), a food bank in Conroe, Texas.\n\nEach request describes ONE mailed check that arrived with the holiday mail. "
    "Your job is to say which donor record it belongs to, or that a person must decide. A Development Coordinator reviews "
    "and keys every gift into Raiser's Edge, the donor database. You never change any record.\n\n" + POLICY
)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["monthly_giving_interest", "email_only_preference", "mail_opt_out", "address_change",
                  "tribute_acknowledgment", "fund_designation"]
    detail: str


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["MATCH", "REVIEW", "NEW"]
    donor_id: str | None
    confidence: Literal["high", "medium", "low"]
    reason: str
    review_question: str | None
    amount_to_record: float | None
    amount_note: str | None
    appeal_code: str | None
    fund: Literal["General operating", "Backpack program (restricted)", "Needs staff decision"]
    actions: list[Action]


def _load_dotenv() -> None:
    """Read ANTHROPIC_API_KEY from a local, gitignored .env if the shell doesn't already set it."""
    import os
    env = Path(__file__).resolve().parents[2] / ".env"
    if os.environ.get("ANTHROPIC_API_KEY") or not env.exists():
        return
    for line in env.read_text().splitlines():
        k, _, v = line.partition("=")
        if k.strip() == "ANTHROPIC_API_KEY" and v.strip():
            os.environ["ANTHROPIC_API_KEY"] = v.strip().strip('"').strip("'")


def cache_key(ev: CheckEvidence, effort: str) -> str:
    blob = json.dumps({"model": MODEL, "v": PROMPT_VERSION, "effort": effort, "system": SYSTEM,
                       "evidence": ev.model_dump(mode="json")}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:24]


class ClaudeKey:
    def __init__(self, cache_dir: Path, effort: str = "medium", offline: bool = False):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.effort = effort
        self.offline = offline
        self._client = None

    def _client_or_none(self):
        if self._client is None and not self.offline:
            import anthropic
            _load_dotenv()
            self._client = anthropic.Anthropic()
        return self._client

    def decide(self, ev: CheckEvidence) -> tuple[Decision | None, dict]:
        """Returns (decision, meta). meta.source is 'cache', 'api' or 'unavailable'. Fails closed: None means a person decides."""
        key = cache_key(ev, self.effort)
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            data = json.loads(path.read_text())
            return Decision.model_validate(data["decision"]), {"source": "cache", **data.get("meta", {})}
        if self.offline:
            return None, {"source": "unavailable", "error": "offline and not in cache"}
        try:
            import anthropic
            client = self._client_or_none()
            resp = client.beta.messages.parse(
                model=MODEL,
                max_tokens=16000,
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": "Evidence for one check (JSON):\n" + ev.model_dump_json(indent=1)}],
                output_format=Decision,
                output_config={"effort": self.effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.APIConnectionError as e:
            return None, {"source": "unavailable", "error": f"connection: {e}"}
        except anthropic.RateLimitError as e:
            return None, {"source": "unavailable", "error": f"rate limited: {e}"}
        except anthropic.APIStatusError as e:
            return None, {"source": "unavailable", "error": f"api {e.status_code}: {e.message}"}
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            return None, {"source": "unavailable", "error": f"stop_reason={resp.stop_reason}"}
        meta = {
            "model": resp.model,
            "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "cache_read_input_tokens": getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
            "cache_creation_input_tokens": getattr(resp.usage, "cache_creation_input_tokens", 0) or 0,
        }
        decision = resp.parsed_output
        path.write_text(json.dumps({"decision": decision.model_dump(mode="json"), "meta": meta}, indent=1))
        return decision, {"source": "api", **meta}

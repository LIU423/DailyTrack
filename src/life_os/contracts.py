import json
import re
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BeforeValidator, BaseModel, ConfigDict, Field, FiniteFloat, TypeAdapter, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Provenance(StrictModel):
    channel: Literal["cli", "file", "agent", "manual"]
    client_id: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    source_ref: str | None = None


class Named(StrictModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("name must not be blank")
        return value


class Payload(Named):
    parent_id: UUID | None


class ModuleRef(StrictModel):
    module_id: UUID


class RenamePayload(ModuleRef, Named):
    pass


class MovePayload(ModuleRef):
    parent_id: UUID | None


Primitive = Literal["number", "integer", "boolean", "text"]


class EventField(Named):
    value_type: Primitive
    required: bool


class EventDefinition(Named):
    id: UUID
    fields: list[EventField] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_fields(self):
        if len({field.name for field in self.fields}) != len(self.fields):
            raise ValueError("event field names must be unique")
        return self


class MetricDefinition(Named):
    id: UUID
    value_type: Primitive
    unit: str | None
    min_value: int | FiniteFloat | None = None
    max_value: int | FiniteFloat | None = None
    aggregation: Literal["sum", "mean", "min", "max", "count", "last", "none"]

    @model_validator(mode="after")
    def compatible(self):
        if self.unit is not None and (not self.unit.strip() or len(self.unit) > 40):
            raise ValueError("unit must be null or a nonblank string of at most 40 characters")
        if self.value_type in ("boolean", "text"):
            if self.unit is not None or self.min_value is not None or self.max_value is not None:
                raise ValueError("boolean/text metrics have no unit or numeric bounds")
            if self.aggregation not in ("count", "last", "none"):
                raise ValueError("aggregation is incompatible with metric type")
        if self.value_type == "integer":
            if any(value is not None and value != int(value) for value in (self.min_value, self.max_value)):
                raise ValueError("integer bounds must be integral")
        if self.min_value is not None and self.max_value is not None and self.min_value > self.max_value:
            raise ValueError("min_value must not exceed max_value")
        return self


class TaskDefaults(StrictModel):
    title_hint: str | None = Field(default=None, min_length=1, max_length=120)
    planned_duration_minutes: int | None = Field(default=None, gt=0)

    @field_validator("title_hint")
    @classmethod
    def nonblank(cls, value):
        if value is not None and not value.strip():
            raise ValueError("title_hint must not be blank")
        return value


class ModuleConfig(StrictModel):
    schema_version: Literal[1] = 1
    event_types: list[EventDefinition] = Field(default_factory=list)
    metrics: list[MetricDefinition] = Field(default_factory=list)
    task_defaults: TaskDefaults | None = None

    @field_validator("schema_version", mode="before")
    @classmethod
    def integer_version(cls, value):
        if type(value) is not int:
            raise ValueError("config schema_version must be an integer")
        return value

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [definition.id for definition in [*self.event_types, *self.metrics]]
        if len(set(ids)) != len(ids):
            raise ValueError("definition IDs must be unique within a configuration")
        return self


class ConfigurePayload(ModuleRef):
    config: ModuleConfig


def nonblank(value):
    if not value.strip():
        raise ValueError("metadata must not be blank")
    return value


def aware_utc(value):
    if value.utcoffset() is None:
        raise ValueError("timestamp requires an offset")
    return value.astimezone(timezone.utc)


Nonblank = Annotated[str, Field(min_length=1), AfterValidator(nonblank)]
AwareUTC = Annotated[datetime, AfterValidator(aware_utc)]
Value = int | FiniteFloat | bool | str


class Confirmation(StrictModel):
    actor: Nonblank
    confirmed_at: AwareUTC
    statement: Nonblank | None = None
    reference: Nonblank | None = None

    @model_validator(mode="after")
    def explicit_statement(self):
        if self.statement is None and self.reference is None:
            raise ValueError("confirmation requires a user statement or reference")
        return self


class Verification(StrictModel):
    actor: Nonblank
    verified_at: AwareUTC
    reference: Nonblank
    content_revision: int = Field(gt=0)


class EvidenceContent(StrictModel):
    evidence_status: Literal["unknown", "unverified", "confirmed", "verified"]
    confirmation: Confirmation | None = None
    verification: Verification | None = None

    @model_validator(mode="after")
    def evidence_fields(self):
        if self.evidence_status == "confirmed" and self.confirmation is None:
            raise ValueError("confirmed requires explicit confirmation")
        if self.evidence_status == "verified" and self.verification is None:
            raise ValueError("verified requires explicit verification")
        if self.evidence_status not in ("confirmed", "verified") and self.confirmation is not None:
            raise ValueError("confirmation does not match evidence status")
        if self.evidence_status != "verified" and self.verification is not None:
            raise ValueError("verification does not match evidence status")
        return self


class RecordContent(EvidenceContent):
    occurred_at: datetime | None
    source_timezone: Nonblank | None = None

    @field_validator("occurred_at")
    @classmethod
    def offset_required(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError("occurred_at requires an offset")
        return value  # Preserve the input offset separately from the stored UTC instant.


class ActivityContent(RecordContent):
    fields: dict[str, Value]
    completion_status: Literal["unknown", "complete", "partial", "incomplete"] | None = None


class MetricContent(RecordContent):
    value: Value
    unit: str | None
    event_id: UUID | None = None
    event_revision: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def paired_link(self):
        if (self.event_id is None) != (self.event_revision is None):
            raise ValueError("event_id and event_revision must be supplied together")
        return self


class DefinitionRef(ModuleRef):
    definition_revision: int = Field(gt=0)


class ActivityPayload(ActivityContent, DefinitionRef):
    event_type_id: UUID


class MetricPayload(MetricContent, DefinitionRef):
    metric_id: UUID


class Correction(StrictModel):
    expected_revision: int = Field(gt=0)
    reason: Nonblank


class ActivityCorrection(ActivityContent, Correction):
    event_id: UUID


class MetricCorrection(MetricContent, Correction):
    observation_id: UUID


Title = Annotated[Nonblank, Field(max_length=120)]
Workflow = Literal["todo", "in_progress", "done", "cancelled"]
Completion = Literal["unknown", "complete", "incomplete"]


class IntentionContent(EvidenceContent):
    workflow_status: Workflow
    completion_status: Completion
    due_at: AwareUTC | None

    @model_validator(mode="after")
    def legal_pair(self):
        if (self.workflow_status == "done") != (self.completion_status == "complete"):
            raise ValueError("done requires complete; other workflows require unknown or incomplete")
        return self


class TaskCreate(IntentionContent, ModuleRef):
    title: Title | None = None
    due_at: AwareUTC | None = None
    planned_duration_minutes: int | None = Field(default=None, gt=0)
    defaults_revision: int | None = Field(default=None, gt=0)
    workflow_status: Workflow = "todo"
    completion_status: Completion = "unknown"

    @model_validator(mode="after")
    def explicit_title(self):
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("explicit title cannot be null")
        return self


class TaskUpdate(IntentionContent, Correction):
    task_id: UUID
    title: Title
    planned_duration_minutes: int | None = Field(gt=0)


class MilestoneContent(IntentionContent):
    title: Title
    task_ids: list[UUID]

    @field_validator("task_ids")
    @classmethod
    def unique_tasks(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("task_ids must be unique")
        return sorted(value, key=str)


class MilestoneCreate(MilestoneContent, ModuleRef):
    due_at: AwareUTC | None = None
    task_ids: list[UUID] = Field(default_factory=list)
    workflow_status: Workflow = "todo"
    completion_status: Completion = "unknown"


class MilestoneUpdate(MilestoneContent, Correction):
    milestone_id: UUID


def offset_time(value):
    if value.utcoffset() is None:
        raise ValueError("timestamp requires an offset")
    try:
        value.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("timestamp is outside the representable UTC range") from exc
    return value


calendar_time_adapter = TypeAdapter(datetime)


def iso_time(value):
    # JSON datetime parsing otherwise accepts epoch-valued strings, inventing UTC.
    if isinstance(value, str):
        if not re.match(r"^\d{4}-\d{2}-\d{2}[Tt ]", value):
            raise ValueError("timestamp requires an ISO calendar date and explicit offset")
        # Reuse the original JSON datetime parser: Python's fromisoformat also
        # accepts second-level offsets that Pydantic cannot serialize faithfully.
        return calendar_time_adapter.validate_json(json.dumps(value), strict=True)
    return value


OffsetTime = Annotated[datetime, BeforeValidator(iso_time), AfterValidator(offset_time)]


class ClosedInterval(StrictModel):
    start_at: OffsetTime
    end_at: OffsetTime
    start_timezone: Nonblank | None = None
    end_timezone: Nonblank | None = None


class ActionTime(StrictModel):
    action_at: OffsetTime
    source_timezone: Nonblank | None = None


class SessionMetadata(StrictModel):
    title: Title
    task_id: UUID | None
    planned_duration_minutes: int | None = Field(gt=0)


class SessionStart(SessionMetadata, ActionTime, EvidenceContent, ModuleRef):
    task_id: UUID | None = None
    planned_duration_minutes: int | None = Field(default=None, gt=0)


class SessionAction(ActionTime, EvidenceContent, Correction):
    session_id: UUID


class SessionRecord(SessionStart):
    workflow_status: Literal["ended", "cancelled"]
    intervals: list[ClosedInterval] = Field(min_length=1)


class SessionUpdate(SessionMetadata, EvidenceContent, Correction):
    session_id: UUID


class SessionCorrect(ActionTime, EvidenceContent, Correction):
    session_id: UUID
    intervals: list[ClosedInterval] = Field(min_length=1)


class OutcomeLinks(StrictModel):
    task_id: UUID | None
    task_revision: int | None = Field(gt=0)
    session_id: UUID | None
    session_revision: int | None = Field(gt=0)
    milestone_id: UUID | None
    milestone_revision: int | None = Field(gt=0)

    @model_validator(mode="after")
    def paired_revisions(self):
        for kind in ("task", "session", "milestone"):
            if (getattr(self, kind + "_id") is None) != (getattr(self, kind + "_revision") is None):
                raise ValueError("association ID and revision must be supplied together")
        return self


class OutcomeContent(OutcomeLinks, EvidenceContent):
    statement: Nonblank
    completion_status: Completion


class OutcomeRecord(OutcomeContent, ModuleRef):
    completion_status: Completion = "unknown"
    task_id: UUID | None = None
    task_revision: int | None = Field(default=None, gt=0)
    session_id: UUID | None = None
    session_revision: int | None = Field(default=None, gt=0)
    milestone_id: UUID | None = None
    milestone_revision: int | None = Field(default=None, gt=0)


class OutcomeCorrect(OutcomeContent, Correction):
    outcome_id: UUID


class Command(StrictModel):
    schema_version: Literal[1]
    command_id: UUID
    issued_at: datetime
    provenance: Provenance

    @field_validator("issued_at")
    @classmethod
    def aware(cls, value):
        if value.utcoffset() is None:
            raise ValueError("issued_at requires an offset")
        return value.astimezone(timezone.utc)


class CreateCommand(Command):
    command_type: Literal["module.create"]
    payload: Payload


class RenameCommand(Command):
    command_type: Literal["module.rename"]
    payload: RenamePayload


class MoveCommand(Command):
    command_type: Literal["module.move"]
    payload: MovePayload


class LifecycleCommand(Command):
    command_type: Literal["module.disable", "module.enable", "module.archive", "module.restore"]
    payload: ModuleRef


class ConfigureCommand(Command):
    command_type: Literal["module.configure"]
    payload: ConfigurePayload


class ActivityRecordCommand(Command):
    command_type: Literal["activity.record"]
    payload: ActivityPayload


class ActivityCorrectCommand(Command):
    command_type: Literal["activity.correct"]
    payload: ActivityCorrection


class MetricRecordCommand(Command):
    command_type: Literal["metric.record"]
    payload: MetricPayload


class MetricCorrectCommand(Command):
    command_type: Literal["metric.correct"]
    payload: MetricCorrection


class TaskCreateCommand(Command):
    command_type: Literal["task.create"]
    payload: TaskCreate


class TaskUpdateCommand(Command):
    command_type: Literal["task.update"]
    payload: TaskUpdate


class MilestoneCreateCommand(Command):
    command_type: Literal["milestone.create"]
    payload: MilestoneCreate


class MilestoneUpdateCommand(Command):
    command_type: Literal["milestone.update"]
    payload: MilestoneUpdate


class SessionStartCommand(Command):
    command_type: Literal["session.start"]
    payload: SessionStart


class SessionActionCommand(Command):
    command_type: Literal["session.pause", "session.resume", "session.end", "session.cancel"]
    payload: SessionAction


class SessionRecordCommand(Command):
    command_type: Literal["session.record"]
    payload: SessionRecord


class SessionUpdateCommand(Command):
    command_type: Literal["session.update"]
    payload: SessionUpdate


class SessionCorrectCommand(Command):
    command_type: Literal["session.correct"]
    payload: SessionCorrect


class OutcomeRecordCommand(Command):
    command_type: Literal["outcome.record"]
    payload: OutcomeRecord


class OutcomeCorrectCommand(Command):
    command_type: Literal["outcome.correct"]
    payload: OutcomeCorrect


COMMANDS = {
    "module.create", "module.rename", "module.move", "module.disable", "module.enable",
    "module.archive", "module.restore", "module.configure",
    "activity.record", "activity.correct", "metric.record", "metric.correct",
    "task.create", "task.update", "milestone.create", "milestone.update",
    "session.start", "session.pause", "session.resume", "session.end", "session.cancel",
    "session.record", "session.update", "session.correct", "outcome.record", "outcome.correct",
}
command_adapter = TypeAdapter(Annotated[
    CreateCommand | RenameCommand | MoveCommand | LifecycleCommand | ConfigureCommand
    | ActivityRecordCommand | ActivityCorrectCommand | MetricRecordCommand | MetricCorrectCommand
    | TaskCreateCommand | TaskUpdateCommand | MilestoneCreateCommand | MilestoneUpdateCommand
    | SessionStartCommand | SessionActionCommand | SessionRecordCommand | SessionUpdateCommand
    | SessionCorrectCommand | OutcomeRecordCommand | OutcomeCorrectCommand,
    Field(discriminator="command_type"),
])


def load_json(raw: str):
    """Read data only; reject duplicate keys and non-finite JSON constants at any depth."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite number")))


def parse(raw: str) -> Command:
    data = load_json(raw)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    if "schema_version" in data and type(data["schema_version"]) is not int:
        raise ValueError("schema_version must be an integer")
    if type(data.get("schema_version")) is int and data["schema_version"] != 1:
        raise ContractError("UNSUPPORTED_VERSION", "Unsupported command version")
    if isinstance(data.get("command_type"), str) and data["command_type"] not in COMMANDS:
        raise ContractError("UNKNOWN_COMMAND", "Unknown command type")
    return command_adapter.validate_json(json.dumps(data, ensure_ascii=False, allow_nan=False))


class ContractError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message
        super().__init__(message)

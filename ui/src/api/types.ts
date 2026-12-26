export interface Project {
  id: string;
  title: string;
  status: string;
}

export interface ProjectCreate {
  title: string;
  status?: "draft" | "active" | "archived";
}

export interface ProjectUpdate {
  title?: string;
  status?: "draft" | "active" | "archived";
}

export interface BibleVersionSummary {
  version: number;
  status: string;
  source: string;
  sha256: string;
  created_at: string;
  approved_at: string | null;
}

export interface BibleVersion extends BibleVersionSummary {
  body: string;
}

export interface ReferenceAsset {
  id: string;
  project_id: string;
  kind: string;
  status: string;
  role: string | null;
  character_id: string | null;
  location_id: string | null;
  prop_id: string | null;
  view: string | null;
  pose: string | null;
  expression: string | null;
  width: number | null;
  height: number | null;
  mime_type: string | null;
  sha256: string;
  has_alpha: boolean | null;
  duration_s: number | null;
  multi_view: boolean;
  approved_at: string | null;
  created_at: string;
  content_url: string;
}

export interface CharacterSummary {
  id: string;
  slug: string;
  name: string;
  kind: string;
  status: string;
  description: string | null;
  reference_count: number;
  approved_reference_count: number;
  bible_version_count: number;
  latest_bible_version: number | null;
  latest_bible_status: string | null;
}

export interface CharacterDetail extends CharacterSummary {
  bible_versions: BibleVersionSummary[];
}

export interface CharacterCreate {
  name: string;
  slug?: string | null;
  kind?: "cat" | "human" | "other";
  description?: string | null;
  status?: "draft" | "active" | "archived";
}

export interface CharacterUpdate {
  name?: string;
  slug?: string | null;
  kind?: "cat" | "human" | "other";
  description?: string | null;
  status?: "draft" | "active" | "archived";
}

export type LibraryKind = "location" | "prop";

export interface LibraryEntity {
  id: string;
  project_id: string;
  slug: string;
  name: string;
  description: string | null;
  status: string;
  reference_count: number;
}

export interface LibraryEntityDetail extends LibraryEntity {
  references: ReferenceAsset[];
}

export interface ReferenceFilters {
  status: string;
  view: string;
  pose: string;
}

export interface ShotSummary {
  id: string;
  scene_id: string;
  project_id: string;
  sequence_no: number;
  status: string;
  target_duration_frames: number | null;
  timeline_fps: number | null;
  start_keyframe_artifact_id: string | null;
  start_keyframe_attempt_id: string | null;
  start_keyframe_content_url: string | null;
  approved_attempt_id: string | null;
}

export interface SceneSummary {
  id: string;
  project_id: string;
  episode_id: string | null;
  sequence_no: number;
  title: string | null;
  shots: ShotSummary[];
}

export interface ShotReference {
  id: string;
  purpose: string;
  reference: ReferenceAsset;
}

export interface CompositionLayerInput {
  reference_asset_id: string;
  z_index: number;
  x: number;
  y: number;
  scale: number;
  rotation: number;
  opacity: number;
}

export interface CompositionLayer extends CompositionLayerInput {
  reference: ReferenceAsset;
}

export interface CompositionSummary {
  revision: number;
  width: number;
  height: number;
  status: string;
  layer_count: number;
  preview_artifact_id: string | null;
  preview_content_url: string | null;
  source_plan_id: string | null;
  layout_mockup: boolean;
  created_at: string;
  approved_at: string | null;
}

export interface Composition extends CompositionSummary {
  layers: CompositionLayer[];
}

export interface CompositionWarning {
  code: string;
  message: string;
  z_index: number;
  reference_asset_id: string;
}

export interface CompositionRender {
  artifact_id: string;
  content_url: string;
  width: number;
  height: number;
  preview_artifact_id: string | null;
  warnings: CompositionWarning[];
  is_layout_mockup: boolean;
}

export interface Attempt {
  id: string;
  kind: string;
  status: string;
  job_id: string | null;
  created_at: string;
  artifact_id: string | null;
  artifact_content_url: string | null;
  composition_revision: number | null;
  visual_plan_revision: number | null;
  workflow_version: string | null;
  model_hash: string | null;
  seed: number | null;
  duration_s: number | null;
  render_parameters: Record<string, unknown> | null;
}

export interface AttemptListItem extends Attempt {
  shot_id: string;
  shot_sequence_no: number;
  scene_id: string;
  scene_title: string | null;
  shot_status: string;
  approved: boolean;
}

export interface AttemptPage {
  items: AttemptListItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AttemptFilters {
  scene_id?: string;
  shot_id?: string;
  kind?: string;
  status?: string;
  limit?: number;
  offset?: number;
}

export interface JobEvent {
  sequence: number;
  event: string;
  stage: string | null;
  progress: number | null;
  attempt_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface JobDetail {
  id: string;
  kind: string;
  status: string;
  shot_id: string | null;
  scene_id: string | null;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  lease_owner: string | null;
  lease_until: string | null;
  run_after: string | null;
  created_at: string;
  updated_at: string;
  last_event: JobEvent | null;
}

export interface KeyframeResult {
  attempt_id: string;
  artifact_id: string;
  artifact_content_url: string;
  /** null — кадр создан из референса, а не из ревизии композиции. */
  composition_revision: number | null;
  status: string;
}

export interface RenderQueued {
  job_id: string;
  status: string;
  shot_id: string;
  start_keyframe_artifact_id: string;
  /** WP-THERMAL-03 (T-07): облегчённая preview-попытка. */
  preview: boolean;
  /** WPC-03: зафиксированный seed и ревизия промпта из job. */
  seed: number | null;
  prompt_revision_id: string | null;
  prompt_revision_version: number | null;
  origin_shot_id: string | null;
  target_shot_id: string;
}

export interface PromptRevision {
  id: string;
  version: number;
  prompt: string;
  negative_prompt: string | null;
  model_id: string | null;
  parameters: Record<string, unknown> | null;
  created_at: string;
  current: boolean;
}

export interface ShotDetail extends ShotSummary {
  references: ShotReference[];
  composition_revisions: CompositionSummary[];
  attempts: Attempt[];
  prompt_revisions: PromptRevision[];
  current_prompt: PromptRevision | null;
  render_ready: boolean;
  render_blockers: string[];
}

export interface SceneUpdate {
  sequence_no?: number;
  title?: string | null;
  episode_id?: string | null;
}

export interface ShotUpdate {
  sequence_no?: number;
  target_duration_frames?: number | null;
  timeline_fps?: number | null;
}

export type PlanRole = "character" | "location" | "prop" | "style" | "storyboard";
export type CameraFraming = "wide" | "medium" | "close_up" | "other";
export type CameraMovement =
  | "static"
  | "pan"
  | "tilt"
  | "dolly"
  | "zoom"
  | "handheld"
  | "other";

export interface PlanReference {
  asset_id: string;
  role: PlanRole;
  entity_id: string | null;
  alias: string;
}

export interface PlanInitialState {
  subject: string;
  position: string;
  action: string;
}

export interface PlanActionBeat {
  order: number;
  subject: string;
  action: string;
  target: string | null;
}

export interface ScenePlanWrite {
  canvas: { width: number; height: number };
  references: PlanReference[];
  camera: { framing: CameraFraming; movement: CameraMovement };
  initial_state: PlanInitialState[];
  action_beats: PlanActionBeat[];
  constraints: {
    preserve_character_identity: boolean;
    preserve_location_layout: boolean;
    no_unreferenced_characters: boolean;
  };
  motion_prompt: string;
  needs_review: boolean;
}

export interface ScenePlanWarning {
  code: string;
  message: string;
}

export interface ScenePlan {
  id: string;
  project_id: string;
  shot_id: string;
  revision: number;
  schema_version: number;
  status: string;
  source: string;
  plan: ScenePlanWrite;
  warnings: ScenePlanWarning[];
  created_at: string;
  approved_at: string | null;
}

export interface ScenePlanCandidate {
  plan: ScenePlanWrite;
  warnings: ScenePlanWarning[];
  source: string;
}

export interface ScenePlanGenerateRequest {
  action: string;
  references: PlanReference[];
  camera: { framing: CameraFraming; movement: CameraMovement };
  canvas: { width: number; height: number };
  use_vision: boolean;
}

export interface LayoutExport {
  artifact_id: string;
  content_url: string;
  size: number;
  mode: string;
  source_composition_revision: number;
  source_artifact_id: string;
  is_layout_mockup: boolean;
}

export interface SeriesRunSummary {
  run_id: string;
  title: string | null;
  status: string;
  total_items: number;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface SeriesItem {
  order: number;
  shot_id: string;
  shot_sequence_no: number;
  status: string;
  job_id: string | null;
  job_status: string | null;
  progress: number | null;
  error_code: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface SeriesRun {
  run_id: string;
  project_id: string;
  title: string | null;
  status: string;
  stop_on_error: boolean;
  manifest_sha256: string | null;
  total_items: number;
  counts: Record<string, number>;
  started_at: string | null;
  finished_at: string | null;
  items: SeriesItem[];
}

export interface SeriesRunCreate {
  title?: string;
  shot_ids?: string[];
  shot_orders?: number[];
  stop_on_error: boolean;
}

/** WP-THERMAL-02 (Q-29): read-only состояние render-agent. */
export interface RenderAgentStatus {
  worker_online: boolean;
  stale: boolean;
  updated_at: string | null;
  age_seconds: number | null;
  worker: string | null;
  profile: string | null;
  rendering: boolean;
  current_job_id: string | null;
  thermal: { state: string; source: string };
  power: {
    source: string | null;
    battery_percent: number | null;
    /** WP-THERMAL-03 (T-06): только чтение `pmset -g`; null = Unknown. */
    low_power_mode: boolean | null;
  };
  memory: {
    pressure: string | null;
    pressure_level: number | null;
    available_mb: number | null;
    /** STAGE 2: swap/level/recovery; null = Unknown. */
    level: number | null;
    reason: string | null;
    swap_used_mb: number | null;
    swap_free_mb: number | null;
    swap_total_mb: number | null;
    swap_growth_mb: number | null;
    recovery_samples: number | null;
  };
  admission: { allowed: boolean | null; reason: string | null; wait_seconds: number | null };
  cooldown: { next_allowed_at: string | null; remaining_seconds: number | null };
  pause: { active: boolean; reason: string | null; since: string | null; waited_seconds: number | null };
  batch: { index: number | null; size: number | null };
  queue: {
    active_render_jobs: number;
    pending_render_jobs: number;
    current_run_id: string | null;
    current_run_status: string | null;
  };
  last_events: {
    ts: string | null;
    event: string | null;
    reason: string | null;
    thermal: string | null;
    job_id: string | null;
  }[];
}

export interface ExportClipInput {
  shot_id: string;
  attempt_id: string;
  trim_start_s?: number;
  trim_end_s?: number;
}

export interface ExportCreate {
  clips: ExportClipInput[];
  audio_artifact_id?: string;
  fps_policy?: "24" | "30" | "source";
  frame?: ExportFrame;
  audio_start_s?: number;
}

export type ExportFrame = "1080x1920" | "1920x1080" | "1280x720";

export interface ExportResult {
  artifact_id: string;
  content_url: string;
  sha256: string;
  bytes: number;
  width: number;
  height: number;
  fps: number;
  duration_s: number;
  clip_count: number;
  audio_artifact_id: string | null;
  created_at: string;
}

export interface PlanWarning {
  code: string;
  message: string;
}

export interface ProjectAudio {
  artifact_id: string;
  content_url: string;
  mime_type: string;
  bytes: number;
  duration_s: number;
}

export type EnergyTier = "low" | "mid" | "high";

export interface TimelineSection {
  start_s: number;
  end_s: number;
  rms: number;
  energy_tier: EnergyTier;
}

export interface Timeline {
  duration_s: number;
  bpm: number | null;
  bpm_confidence: number;
  meter: string;
  beats: number[];
  downbeats: number[];
  sections: TimelineSection[];
  method: string;
  analysis_rate_hz: number;
  warnings: PlanWarning[];
}

export interface PlanShot {
  order: number;
  start_s: number;
  end_s: number;
  action: string;
  prompt: string;
  framing: CameraFraming;
  camera_movement: CameraMovement;
}

export interface PlanScene {
  order: number;
  section_index: number;
  title: string;
  intent: string;
  energy_tier: EnergyTier;
  start_s: number;
  end_s: number;
  shots: PlanShot[];
}

export interface ProductionPlanBody {
  schema_version: number;
  logline: string;
  scenes: PlanScene[];
  notes: string[];
  needs_review: boolean;
}

export interface ProductionPlan {
  id: string;
  project_id: string;
  revision: number;
  schema_version: number;
  status: string;
  source: string;
  audio_artifact_id: string | null;
  timeline: Timeline;
  plan: ProductionPlanBody;
  warnings: PlanWarning[];
  created_at: string;
}

export interface PlanGenerateRequest {
  brief?: string;
  use_llm: boolean;
}

/** WP-VOICE-02: готовая запись шота (`reference_assets(role='shot_audio')` + link). */
export interface ShotAudio {
  reference_asset_id: string;
  shot_id: string;
  link_id: string;
  status: string;
  selected: boolean;
  sha256: string;
  mime_type: string | null;
  duration_s: number;
  sample_rate: number | null;
  channels: number | null;
  codec: string | null;
  format_name: string | null;
  original_name: string | null;
  content_url: string;
  work_sample_rate: number;
  work_channels: number;
  envelope_rate_hz: number;
  speech_ratio: number | null;
  speech_segments: { start_s: number; end_s: number }[];
  silence_segments: { start_s: number; end_s: number }[];
  approved_at: string | null;
  created_at: string;
}

export interface ShotAudioWaveform {
  reference_asset_id: string;
  duration_s: number;
  buckets: number;
  peaks: number[];
}

/** Нормализованная область рта (0…1) и параметры чувствительности. */
export interface MouthCalibration {
  id: string;
  project_id: string;
  shot_id: string;
  reference_asset_id: string | null;
  keyframe_artifact_id: string | null;
  x: number;
  y: number;
  width: number;
  height: number;
  rotation: number;
  max_open: number;
  sensitivity: number;
  smoothing: number;
  created_at: string;
  updated_at: string;
}

export interface MouthCalibrationInput {
  reference_asset_id?: string;
  keyframe_artifact_id?: string;
  x: number;
  y: number;
  width: number;
  height: number;
  rotation: number;
  max_open: number;
  sensitivity: number;
  smoothing: number;
}

export interface MouthAnimationRequest {
  source_kind?: "image" | "video";
  reference_asset_id?: string;
  audio_asset_id?: string;
  calibration_id?: string;
  // WP-VOICE-06: legacy-движок по умолчанию, новый — viseme_frame_blend_v1.
  engine?: "mouth_animation_mvp" | "viseme_frame_blend_v1";
  timing?: unknown;
  blend_ms?: number;
  min_hold_ms?: number;
  close_in_silence?: boolean;
  use_rhubarb?: boolean;
}

/** WP-VOICE-06: один кадр морды из набора `viseme_<state>`. */
export interface VisemeVariant {
  state: string;
  reference_asset_id: string | null;
  status: string;
  approved: boolean;
  implicit: boolean;
  width: number | null;
  height: number | null;
  sha256: string;
  content_url: string;
}

export interface VisemeBlocker {
  code: string;
  state: string;
  message: string;
}

/** Отчёт совместимости набора: готовность, блокеры и метрики. */
export interface VisemeSetReport {
  shot_id: string;
  source_reference_asset_id: string | null;
  source_artifact_id: string | null;
  calibration_id: string;
  variants: VisemeVariant[];
  missing: string[];
  ready: boolean;
  blockers: VisemeBlocker[];
  metrics: {
    outside_ratio_max?: number;
    inside_ratio?: Record<string, number>;
    flicker_ratio?: number;
    thresholds?: Record<string, number>;
  };
  preview_url: string;
}

export interface MouthAnimationResult {
  shot_id: string;
  job_id: string;
  attempt_id: string;
  artifact_id: string;
  content_url: string;
  sha256: string;
  bytes: number;
  width: number;
  height: number;
  fps: number;
  frames: number;
  duration_s: number;
  audio_asset_id: string;
  calibration_id: string;
  mode: string;
  limitation: string;
}

/** WP-VIDEO-CONTINUATION-02: исходное видео шота (`artifacts.source='upload'`). */
export interface ContinuationSource {
  artifact_id: string;
  project_id: string;
  shot_id: string;
  /** WPC-03: шот-источник; null — исторические загрузки 02A. */
  origin_shot_id: string | null;
  sha256: string;
  mime_type: string;
  bytes: number;
  duration_s: number;
  width: number;
  height: number;
  fps: number | null;
  codec: string | null;
  format_name: string | null;
  has_audio: boolean;
  frame_count: number | null;
  extend_compatible: boolean;
  warnings: string[];
  original_name: string | null;
  content_url: string;
  created_at: string;
}

export type FramePosition = "first" | "last" | "time_s";

/** Кадр, извлечённый из видео: `reference_assets(role='continuation_frame')`. */
export interface ContinuationFrame {
  reference_asset_id: string;
  shot_id: string;
  status: string;
  role: string;
  position: FramePosition | null;
  time_s: number | null;
  source_artifact_id: string | null;
  source_sha256: string | null;
  sha256: string;
  width: number | null;
  height: number | null;
  mime_type: string | null;
  content_url: string;
  approved_at: string | null;
  created_at: string;
}

export interface ContinuationInventory {
  sources: ContinuationSource[];
  frames: ContinuationFrame[];
}

export interface SeamMetrics {
  ssim: number;
  mean_abs_diff: number;
  luma_delta_ratio: number;
  changed_ratio: number;
}

export interface BaselineMetrics {
  samples: number;
  ssim_mean: number;
  ssim_min: number;
  mean_abs_diff_mean: number;
}

/** Диагностика стыка; не подтверждает качество персонажа автоматически. */
export interface Continuity {
  status: string;
  diagnostic: boolean;
  source_artifact_id: string | null;
  attempt_id: string | null;
  seam: SeamMetrics | null;
  baseline: BaselineMetrics | null;
  jump_ratio: number | null;
  notes: string[];
}

export interface JobSummary {
  id: string;
  kind: string;
  status: string;
  shot_id: string | null;
  scene_id: string | null;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  lease_owner: string | null;
  lease_until: string | null;
  run_after: string | null;
  created_at: string;
  updated_at: string;
}

export interface PresetInfo {
  name: string;
  label: string;
  aspect_ratio: string;
  long_side: number;
  width: number;
  height: number;
  cfg_scale: number;
  measured: boolean;
  measured_runs: number;
  avg_render_seconds: number | null;
  note: string;
}

export interface PresetsResponse {
  hardware: {
    system: string;
    machine: string;
    model: string | null;
    chip: string | null;
    cpu_count: number | null;
    total_memory_bytes: number | null;
    available_memory_bytes: number | null;
    apple_silicon: boolean;
    control_plane_only: boolean;
  };
  presets: PresetInfo[];
  recommended: string | null;
  reason: string;
}

export interface QuickInput {
  id: string;
  content_url: string;
  sha256: string;
  bytes: number;
  mime_type: string;
  width: number;
  height: number;
}

export interface QuickGeneration {
  id: string;
  job_id: string;
  status: string;
  error_code: string | null;
  prompt: string;
  workflow: string;
  preset: string | null;
  seed: number;
  width: number;
  height: number;
  frames: number;
  fps: number;
  cfg_scale: number;
  input_artifact_id: string | null;
  input_content_url: string | null;
  attempt_id: string | null;
  output_artifact_id: string | null;
  output_content_url: string | null;
  created_at: string;
}

export interface QuickGenerateRequest {
  prompt: string;
  input_artifact_id?: string;
  input_reference_id?: string;
  input_project_id?: string;
  workflow: "ltx23_mlx_q4_i2v";
  preset: "safe" | "wide" | "legacy_512";
  seed?: number;
  width?: number;
  height?: number;
  frames?: number;
  fps?: number;
  cfg_scale?: number;
}

// DECISIONS §4.35: кадр по нескольким референсам (FLUX.2 klein).
export interface RefKeyframeRequest {
  reference_asset_ids: string[];
  prompt: string;
  video_width: number;
  video_height: number;
  seed: number | null;
  /** §4.38: "end" — конечный кадр из стартового кадра шота (image 1). */
  role?: "start" | "end";
}

export interface RefKeyframeQueued {
  job_id: string;
  status: string;
  shot_id: string;
  reference_asset_ids: string[];
  image_width: number;
  image_height: number;
  video_width: number;
  video_height: number;
  seed: number;
}

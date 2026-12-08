import type { Timeline } from "../api/types";

export function AudioSections({ timeline, showBeats = false }: { timeline: Timeline; showBeats?: boolean }) {
  const duration = timeline.duration_s > 0 ? timeline.duration_s : 1;
  return (
    <div className="audio-sections" role="img" aria-label="Энергетические секции песни">
      {timeline.sections.map((section, index) => (
        <span
          key={`${section.start_s}-${index}`}
          className={`audio-sections__section audio-sections__section--${section.energy_tier}`}
          style={{ width: `${((section.end_s - section.start_s) / duration) * 100}%` }}
          title={`${section.start_s.toFixed(1)}–${section.end_s.toFixed(1)} с · ${section.energy_tier}`}
        />
      ))}
      {showBeats && timeline.beats.map((beat, index) => (
        <i key={`${beat}-${index}`} className="audio-sections__beat" style={{ left: `${(beat / duration) * 100}%` }} />
      ))}
    </div>
  );
}

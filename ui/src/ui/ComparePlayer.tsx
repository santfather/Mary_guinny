import { useEffect, useRef, useState } from "react";

import type { Attempt } from "../api/types";
import { needsSync } from "../compareSync";

function playable(attempt: Attempt): boolean {
  return attempt.kind === "video" && attempt.artifact_content_url !== null;
}

export function ComparePlayer({ attempts, videoRef }: {
  attempts: Attempt[];
  videoRef?: React.RefObject<HTMLVideoElement | null>;
}) {
  const refs = useRef<Record<string, HTMLVideoElement | null>>({});
  const [playing, setPlaying] = useState(false);
  const [audioId, setAudioId] = useState<string | null>(null);
  const [duration, setDuration] = useState(0);
  const [position, setPosition] = useState(0);
  const videos = attempts.filter(playable);

  useEffect(() => {
    if (videoRef !== undefined) videoRef.current = videos[0] === undefined ? null : refs.current[videos[0].id];
  });

  useEffect(() => {
    const lead = videos[0] === undefined ? null : refs.current[videos[0].id];
    if (lead === null) return;
    const sync = () => {
      for (const video of Object.values(refs.current)) {
        if (video === null || video === lead) continue;
        if (needsSync(lead.currentTime, video.currentTime)) video.currentTime = lead.currentTime;
      }
    };
    const onSeeked = () => sync();
    const timer = window.setInterval(() => { if (!lead.paused) sync(); }, 250);
    lead.addEventListener("seeked", onSeeked);
    const onTime = () => setPosition(lead.currentTime);
    const onMeta = () => setDuration(lead.duration);
    lead.addEventListener("timeupdate", onTime);
    lead.addEventListener("loadedmetadata", onMeta);
    return () => {
      window.clearInterval(timer);
      lead.removeEventListener("seeked", onSeeked);
      lead.removeEventListener("timeupdate", onTime);
      lead.removeEventListener("loadedmetadata", onMeta);
    };
  }, [videos]);

  function toggle(): void {
    if (playing) {
      for (const video of Object.values(refs.current)) video?.pause();
      setPlaying(false);
    } else {
      for (const video of Object.values(refs.current)) if (video !== null) void video.play();
      setPlaying(true);
    }
  }

  function seek(value: number): void {
    setPosition(value);
    for (const video of Object.values(refs.current)) if (video !== null) video.currentTime = value;
  }

  function step(delta: number): void {
    seek(Math.max(0, Math.min(duration, position + delta)));
  }

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target !== null && target.closest("input, textarea, select, [contenteditable='true']") !== null) return;
      if (event.key === ",") { event.preventDefault(); step(-1 / 24); }
      if (event.key === ".") { event.preventDefault(); step(1 / 24); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [duration, position]);

  function toggleAudio(id: string): void {
    setAudioId((current) => current === id ? null : id);
  }

  return (
    <div className="compare-player">
      <div className="compare-player__grid">
        {attempts.map((attempt) => {
          const canPlay = playable(attempt);
          return (
            <div className="compare-player__cell" key={attempt.id}>
              {canPlay ? (
                <video
                  ref={(element) => { refs.current[attempt.id] = element; }}
                  src={attempt.artifact_content_url ?? undefined}
                  controls
                  muted={audioId !== attempt.id}
                  preload="metadata"
                />
              ) : attempt.artifact_content_url !== null ? (
                <img src={attempt.artifact_content_url} alt={`Дубль ${attempt.id.slice(0, 8)}`} />
              ) : (
                <div className="compare-player__empty">Нет артефакта</div>
              )}
              <div className="compare-player__meta">
                <span>{attempt.kind} · {attempt.status}</span>
                {canPlay && <button type="button" className="compare-player__sound" onClick={() => toggleAudio(attempt.id)} aria-label="Звук этого дубля">{audioId === attempt.id ? "🔊" : "🔇"}</button>}
              </div>
            </div>
          );
        })}
      </div>
      <div className="compare-player__scrubber">
        <input type="range" min={0} max={duration || 0} step={0.01} value={position} onChange={(event) => seek(Number(event.target.value))} aria-label="Позиция сравнения" />
        <span>{position.toFixed(1)} / {duration.toFixed(1)} с</span>
      </div>
      <div className="compare-player__actions">
        <button type="button" className="button button--small button--secondary" onClick={toggle}>{playing ? "Пауза" : "Играть все"}</button>
        <button type="button" className="button button--small button--secondary" onClick={() => step(-1 / 24)} aria-label="Предыдущий кадр">‹ кадр</button>
        <button type="button" className="button button--small button--secondary" onClick={() => step(1 / 24)} aria-label="Следующий кадр">кадр ›</button>
        <span className="muted">Space — play/pause, , . — кадр</span>
      </div>
    </div>
  );
}

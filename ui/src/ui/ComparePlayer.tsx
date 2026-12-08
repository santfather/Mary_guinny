import { useEffect, useRef, useState } from "react";

import type { Attempt } from "../api/types";

function playable(attempt: Attempt): boolean {
  return attempt.kind === "video" && attempt.artifact_content_url !== null;
}

export function ComparePlayer({ attempts, videoRef }: {
  attempts: Attempt[];
  videoRef?: React.RefObject<HTMLVideoElement | null>;
}) {
  const refs = useRef<Record<string, HTMLVideoElement | null>>({});
  const [playing, setPlaying] = useState(false);
  const videos = attempts.filter(playable);

  useEffect(() => {
    if (videoRef !== undefined) videoRef.current = videos[0] === undefined ? null : refs.current[videos[0].id];
  });

  function toggle(): void {
    if (playing) {
      for (const video of Object.values(refs.current)) video?.pause();
      setPlaying(false);
    } else {
      for (const video of Object.values(refs.current)) {
        if (video !== null) void video.play();
      }
      setPlaying(true);
    }
  }

  return (
    <div className="compare-player">
      <div className="compare-player__grid">
        {attempts.map((attempt) => (
          <div className="compare-player__cell" key={attempt.id}>
            {playable(attempt) ? (
              <video
                ref={(element) => { refs.current[attempt.id] = element; }}
                src={attempt.artifact_content_url ?? undefined}
                controls
                muted
                preload="metadata"
              />
            ) : attempt.artifact_content_url !== null ? (
              <img src={attempt.artifact_content_url} alt={`Дубль ${attempt.id.slice(0, 8)}`} />
            ) : (
              <div className="compare-player__empty">Нет артефакта</div>
            )}
            <span>{attempt.kind} · {attempt.status}</span>
          </div>
        ))}
      </div>
      <button type="button" className="button button--small button--secondary" onClick={toggle}>{playing ? "Пауза" : "Играть все"}</button>
    </div>
  );
}

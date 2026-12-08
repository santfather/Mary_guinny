import { api } from "../api/client";
import type { AttemptListItem, CharacterSummary, ExportResult, Project, RenderAgentStatus, SceneSummary } from "../api/types";
import { StateView } from "../components/StateView";
import { StatusBadge } from "../components/StatusBadge";
import { useAsync } from "../hooks/useAsync";
import { Icon, type IconName } from "../ui/icons";

interface OverviewData {
  characters: CharacterSummary[];
  scenes: SceneSummary[];
  attempts: AttemptListItem[];
  exports: ExportResult[];
}

function pipelineLink(hash: string) {
  return hash;
}

export function OverviewPage({ project, agent }: { project: Project; agent: RenderAgentStatus | null }) {
  const overview = useAsync<OverviewData>(
    () => Promise.all([
      api.characters(project.id),
      api.scenes(project.id),
      api.projectAttempts(project.id, { limit: 100 }),
      api.exports(project.id),
    ]).then(([characters, scenes, attempts, exports]) => ({
      characters,
      scenes,
      attempts: attempts.items,
      exports,
    })),
    [project.id],
  );

  if (overview.state.status === "loading") return <StateView kind="loading" title="Загрузка обзора" />;
  if (overview.state.status === "error") {
    return <StateView kind="error" title="Не удалось загрузить обзор" message={overview.state.error.message} onRetry={overview.reload} />;
  }

  const { characters, scenes, attempts, exports } = overview.state.data;
  const shots = scenes.flatMap((scene) => scene.shots);
  const framesReady = shots.filter((shot) => shot.start_keyframe_content_url !== null).length;
  const approvedShots = shots.filter((shot) => shot.approved_attempt_id !== null).length;
  const approvedRefs = characters.reduce((sum, character) => sum + character.approved_reference_count, 0);

  const steps: { label: string; value: string; done: boolean; href: string; icon: IconName }[] = [
    { label: "Персонажи", value: `${characters.length}`, done: characters.length > 0 && approvedRefs > 0, href: "#/characters", icon: "users" },
    { label: "Кадры", value: `${framesReady}/${shots.length}`, done: shots.length > 0 && framesReady === shots.length, href: "#/shots", icon: "grid" },
    { label: "Дубли", value: `${approvedShots}/${shots.length}`, done: shots.length > 0 && approvedShots === shots.length, href: "#/attempts", icon: "layers" },
    { label: "Сборка", value: `${exports.length}`, done: exports.length > 0, href: "#/exports", icon: "play" },
  ];

  let next: { title: string; href: string; action: string } | null = null;
  if (characters.length === 0) next = { title: "Добавьте первого персонажа", href: "#/characters", action: "К персонажам" };
  else if (approvedRefs === 0) next = { title: "Утвердите хотя бы один референс", href: "#/characters", action: "К референсам" };
  else if (shots.length === 0) next = { title: "Создайте сцену и шот", href: "#/shots", action: "К раскадровке" };
  else if (framesReady < shots.length) next = { title: `У ${shots.length - framesReady} шотов нет стартового кадра`, href: "#/shots", action: "Перейти к шотам" };
  else if (attempts.length === 0) next = { title: "У шотов ещё нет дублей", href: "#/shots", action: "Запустить рендер" };
  else if (approvedShots < shots.length) next = { title: `Утвердите дубли: ${approvedShots}/${shots.length}`, href: "#/attempts", action: "К дублям" };
  else if (exports.length === 0) next = { title: "Утверждённые дубли готовы к сборке", href: "#/exports", action: "Собрать ролик" };

  const recent = attempts.slice(0, 4);
  const latestExport = exports[0] ?? null;
  const active = agent?.rendering === true;

  return (
    <section className="page overview">
      <header className="overview-hero">
        <div>
          <p className="caption">Проект</p>
          <h1>{project.title}</h1>
          <p>
            {shots.length} шотов · {characters.length} персонажей · {approvedShots} утверждённых дублей
          </p>
        </div>
        <StatusBadge status={project.status} />
      </header>

      <section className="panel">
        <div className="panel__head"><h2>Пайплайн</h2><span className="muted">следующий шаг — один</span></div>
        <div className="overview-steps">
          {steps.map((step) => (
            <a className={`overview-step ${step.done ? "is-done" : ""}`} href={pipelineLink(step.href)} key={step.label}>
              <Icon name={step.icon} size={18} />
              <span>{step.label}</span>
              <strong>{step.value}</strong>
              {step.done && <Icon name="check" size={14} />}
            </a>
          ))}
        </div>
        {next !== null && (
          <div className="overview-next">
            <span>Следующий шаг: <strong>{next.title}</strong></span>
            <a className="ms-button ms-button--primary" href={next.href}>{next.action} <Icon name="external" size={14} /></a>
          </div>
        )}
      </section>

      <div className="overview-grid">
        <section className="panel">
          <div className="panel__head"><h2>Сейчас</h2><span className={`ms-status ${active ? "ms-status--info" : "ms-status--muted"}`}>{active ? "идёт рендер" : "простой"}</span></div>
          {agent?.rendering === true && agent.current_job_id !== null ? (
            <a className="overview-current" href="#/jobs"><Icon name="bolt" size={20} /><span>Задача {agent.current_job_id.slice(0, 8)}</span><small>очередь: {(agent.queue.active_render_jobs ?? 0) + (agent.queue.pending_render_jobs ?? 0)}</small></a>
          ) : (
            <p className="muted">Активных рендеров нет. Следующий шот можно поставить в очередь из раскадровки.</p>
          )}
        </section>

        <section className="panel">
          <div className="panel__head"><h2>Последние дубли</h2><a className="ms-link-button" href="#/attempts">Все дубли</a></div>
          {recent.length === 0 ? <p className="muted">Дублей пока нет.</p> : (
            <div className="overview-attempts">
              {recent.map((attempt) => (
                <a key={attempt.id} className="overview-attempt" href={`#/attempts?shot=${attempt.shot_id}`}>
                  {attempt.artifact_content_url !== null && attempt.kind === "video" ? (
                    <video src={attempt.artifact_content_url} preload="metadata" muted />
                  ) : <span className="overview-attempt__placeholder"><Icon name="film" size={20} /></span>}
                  <span>шот {attempt.shot_sequence_no}</span>
                  <StatusBadge status={attempt.status} />
                </a>
              ))}
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel__head"><h2>Последний экспорт</h2><a className="ms-link-button" href="#/exports">Сборка</a></div>
          {latestExport === null ? <p className="muted">Экспортов пока нет.</p> : (
            <div className="overview-export">
              <video src={latestExport.content_url} preload="metadata" muted />
              <div><strong>{latestExport.width}×{latestExport.height} · {latestExport.fps} fps</strong><span>{latestExport.duration_s.toFixed(1)} с · {latestExport.clip_count} клипов</span><a className="ms-link-button" href={latestExport.content_url} download>Скачать</a></div>
            </div>
          )}
        </section>
      </div>
    </section>
  );
}

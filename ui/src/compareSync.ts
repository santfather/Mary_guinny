export function needsSync(lead: number, follower: number, threshold = 0.08): boolean {
  return Number.isFinite(lead) && Number.isFinite(follower) && Math.abs(lead - follower) > threshold;
}

export type TimedBlock = { height: number; timestamp: number };

/** Display contiguous header gaps oldest to newest; invalid/nonpositive gaps stay unavailable. */
export function chronologicalHeaderIntervals(blocks: TimedBlock[]) {
  const ordered = [...blocks].sort((a, b) => a.height - b.height);
  return ordered.slice(1).map((block, index) => {
    const prior = ordered[index];
    const seconds = block.timestamp - prior.timestamp;
    return { height: block.height,
      minutes: block.height === prior.height + 1 && seconds > 0 ? seconds / 60 : null };
  });
}

export function observedPoolShare(blocks: number, total: number): number | null {
  if (!Number.isInteger(blocks) || blocks < 0 || !Number.isInteger(total) || total <= 0 || blocks > total) return null;
  return blocks / total;
}

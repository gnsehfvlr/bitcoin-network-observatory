import { describe, expect, it } from 'vitest';
import { chronologicalHeaderIntervals, observedPoolShare } from '../../lib/analytics';

describe('observation display calculations', () => {
  it('sorts header gaps and does not turn a backward timestamp into zero activity', () => {
    const points = chronologicalHeaderIntervals([
      { height: 4, timestamp: 2200 }, { height: 2, timestamp: 1000 },
      { height: 3, timestamp: 1600 }, { height: 5, timestamp: 2100 },
    ]);
    expect(points).toEqual([
      { height: 3, minutes: 10 }, { height: 4, minutes: 10 }, { height: 5, minutes: null },
    ]);
  });

  it('keeps missing heights unavailable and bounds share inputs', () => {
    expect(chronologicalHeaderIntervals([{ height: 1, timestamp: 100 }, { height: 3, timestamp: 700 }])[0].minutes).toBeNull();
    expect(observedPoolShare(4, 10)).toBe(0.4);
    expect(observedPoolShare(11, 10)).toBeNull();
    expect(observedPoolShare(0, 0)).toBeNull();
  });
});

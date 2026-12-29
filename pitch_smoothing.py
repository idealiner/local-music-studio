"""Conservative correction of brief, isolated pitch-tracker excursions.

Works on RMVPE's 10 ms frames before RVC interpolates unvoiced gaps.
No note quantization, scale snapping or low-pass filtering is performed.
"""
import warnings
import numpy as np


def smooth_pitch_slips(f0):
    """Return (pitch, metrics), changing only bounded 10-50 ms excursions.

    Large excursions must return to a similar voiced pitch on both sides.
    Unvoiced boundaries, sustained notes, gradual slides and small vibrato
    are left alone. Fast intentional ornaments can resemble tracker errors;
    callers must keep this processing opt-in.
    """
    source = np.asarray(f0)
    if source.ndim != 1 or not np.isfinite(source).all() or (source < 0).any():
        raise ValueError('Pitch must be a finite, nonnegative one-dimensional track.')
    result = source.copy()
    metrics = {'enabled': True, 'algorithm': 'isolated-excursion-v1',
               'frame_ms': 10, 'max_slip_ms': 50, 'threshold_semitones': 3.0,
               'changed_frames': 0, 'corrected_slips': 0, 'total_frames': len(source)}
    if len(source) < 11:
        return result, metrics
    voiced = source > 0
    notes = np.full(len(source), np.nan)
    notes[voiced] = 12 * np.log2(source[voiced] / 440.)
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(notes, 5, mode='edge'), 11)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        baseline = np.nanmedian(windows, axis=1)
    candidate = voiced & (np.abs(notes - baseline) > 3.)
    edges = np.diff(np.r_[False, candidate, False].astype(np.int8))
    for start, end in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if end - start > 5 or start < 4 or end + 4 > len(source):
            continue
        # Never bridge a breath/consonant or a real transition between notes.
        if not voiced[start-4:end+4].all():
            continue
        left, right = notes[start-4:start], notes[end:end+4]
        if np.ptp(left) > 1.5 or np.ptp(right) > 1.5:
            continue
        if abs(np.median(left) - np.median(right)) > 1.5:
            continue
        if abs(notes[start] - notes[start-1]) <= 3 or abs(notes[end-1] - notes[end]) <= 3:
            continue
        interpolated = np.linspace(notes[start-1], notes[end], end-start+2)[1:-1]
        if not (np.abs(notes[start:end] - interpolated) > 3).all():
            continue
        result[start:end] = 440 * 2 ** (interpolated / 12)
        metrics['changed_frames'] += int(end-start)
        metrics['corrected_slips'] += 1
    return result, metrics


class SmoothPitchTracker:
    """Wrap the existing tracker without changing the shared RVC installation."""
    def __init__(self, tracker, folder, reduce_artifacts=False, apply_smoothing=True):
        self.tracker = tracker
        self.folder = folder
        self.metrics = None
        self.reduce_artifacts = reduce_artifacts
        self.last_pitch = None
        self.apply_smoothing = apply_smoothing

    def infer_from_audio(self, *args, **kwargs):
        raw = self.tracker.infer_from_audio(*args, **kwargs)
        if self.apply_smoothing or self.reduce_artifacts:
            smooth, self.metrics = smooth_pitch_slips(raw)
        else:
            smooth = np.asarray(raw).copy()
            self.metrics = {'enabled':False,'algorithm':'observe-only','changed_frames':0,'corrected_slips':0,'total_frames':len(raw)}
        if self.reduce_artifacts:
            from artifact_reduction import repair_octave_bursts
            smooth, events = repair_octave_bursts(smooth)
            self.metrics['artifact_reduction'] = {'algorithm':'bounded-octave-v1',
                'max_octave_burst_ms':150,'events':events,'corrected_bursts':len(events)}
            self.metrics['changed_frames'] = int(np.count_nonzero(raw != smooth))
            self.metrics['corrected_slips'] += len(events)
        # Keep a separate copy: upstream gap interpolation mutates the returned array.
        self.last_pitch = smooth.copy()
        # Private diagnostics permit a real before/after audit, including voicing.
        np.savez(self.folder/'pitch-tracks.npz', raw=raw, smoothed=smooth)
        return smooth

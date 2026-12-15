"""Admissible bounds on pending path groups and all their descendants."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class _Envelope:
    primary: tuple[int, int, int, int]
    labels: int
    repeated: bool
    junctions: int
    intensities: tuple[float, ...]
    precursor_start: bool


def _best(first, second):
    if first.primary != second.primary:
        return first if first.primary > second.primary else second
    if first.intensities == second.intensities:
        intensities = first.intensities
    elif first.junctions == second.junctions:
        # Take a maximum at each position, then add in route order with the
        # prefix at comparison time. This also bounds float rounding.
        intensities = tuple(map(max, first.intensities, second.intensities))
    else:
        intensities = (first if first.junctions > second.junctions else second).intensities
    return _Envelope(first.primary, first.labels | second.labels, first.repeated or second.repeated,
                     max(first.junctions, second.junctions), intensities, first.precursor_start or second.precursor_start)


class PathBounds:
    """Summarize a fixed number of future edges for each possible final branch.

    Strong peaks, distinguishing peaks, strict steps and composition steps
    determine the leading five ranking fields for a fixed prefix and final
    depth. Only tied completions need bounds on repeat losses, junctions and
    intensity. The separate bounds may use different qualifying routes.
    """

    def __init__(self, successors, peak_features):
        self.successors = successors
        self.peak_features = peak_features
        self.tails = {}
        self.continuations = {}
        self.label_masks = {}
        self.edge_masks = {}

    def _mask(self, labels):
        if labels not in self.edge_masks:
            mask = 0
            for label in labels:
                if label not in self.label_masks:
                    self.label_masks[label] = 1 << len(self.label_masks)
                mask |= self.label_masks[label]
            self.edge_masks[labels] = mask
        return self.edge_masks[labels]

    def _prepend(self, branch, edge, rest, seed, current):
        strong, distinguishing, junction, intensity = self.peak_features(branch, edge.target)
        intensities = (intensity,)
        if seed:
            source_strong, source_distinguishing, source_junction, source_intensity = self.peak_features(branch, edge.source)
            strong += source_strong
            distinguishing += source_distinguishing
            junction += source_junction
            intensities = (source_intensity, intensity)
        strict, supported = edge.strict, edge.candidate is not None
        if rest is not None:
            rest_strong, rest_distinguishing, rest_strict, rest_supported = rest.primary
            strong += rest_strong
            distinguishing += rest_distinguishing
            strict += rest_strict
            supported += rest_supported
        primary = strong, distinguishing, strict, supported
        if current is not None and primary < current.primary:
            return current
        labels = self._mask(edge.labels)
        precursor_start = seed and edge.source is None
        if rest is None:
            candidate = _Envelope(primary, labels, False, junction, intensities, precursor_start)
        else:
            candidate = _Envelope(primary, labels | rest.labels, rest.repeated or bool(labels & rest.labels),
                                  junction + rest.junctions, intensities + rest.intensities, precursor_start)
        return _best(current, candidate) if current is not None else candidate

    def _extensions(self, branch, target, target_ion, steps):
        key = branch, target, target_ion, steps
        if key not in self.continuations:
            result = {}
            for next_branch, choices in self.successors(branch, target, target_ion):
                for final, env in self._tails_at(next_branch, choices, steps, 0):
                    result[final] = _best(result[final], env) if final in result else env
            self.continuations[key] = result
        return self.continuations[key]

    def _fixed_extension(self, branch, edge, steps):
        key = branch, edge.target, edge.target_ion, steps
        if key not in self.continuations:
            best = None
            for _, choices in self.successors(branch, edge.target, edge.target_ion):
                possible = self._fixed_tail(branch, choices, steps, 0, False)
                if possible is not None:
                    best = _best(best, possible) if best is not None else possible
            self.continuations[key] = best
        return self.continuations[key]

    def _fixed_tail(self, branch, options, steps, index, seed):
        # Once a formula is bound, every compatible suffix stays in the
        # same branch. Store one envelope per cursor in that case.
        key = branch, id(options), steps, seed
        if key not in self.tails:
            self.tails[key] = [None] * len(options), len(options)
        tails, first = self.tails[key]
        if index >= first:
            return tails[index]
        best = tails[first] if first < len(options) else None
        for cursor in range(first - 1, index - 1, -1):
            edge = options[cursor]
            if steps == 1:
                best = self._prepend(branch, edge, None, seed, best)
            elif extension := self._fixed_extension(branch, edge, steps - 1):
                best = self._prepend(branch, edge, extension, seed, best)
            tails[cursor] = best
        self.tails[key] = tails, index
        return best

    def _tails_at(self, branch, options, steps, index, seed=False):
        if branch[1] is not None:
            env = self._fixed_tail(branch, options, steps, index, seed)
            return ((branch, env),) if env is not None else ()
        return self._unbound_tail(branch, options, steps, index, seed).items()

    def _unbound_tail(self, branch, options, steps, index, seed):
        """Index each pending sibling suffix once, starting at the requested cursor."""
        key = branch, id(options), steps, seed
        if key not in self.tails:
            self.tails[key] = [None] * len(options), len(options)
        tails, first = self.tails[key]
        if index >= first:
            return tails[index]
        later = tails[first] if first < len(options) else {}
        for cursor in range(first - 1, index - 1, -1):
            edge = options[cursor]
            if steps == 1:
                current = later.get(branch)
                env = self._prepend(branch, edge, None, seed, current)
                if env is not current:
                    later = {branch: env}
            else:
                updates = {}
                for final, extension in self._extensions(branch, edge.target, edge.target_ion, steps - 1).items():
                    current = later.get(final)
                    env = self._prepend(final, edge, extension, seed, current)
                    if env is not current:
                        updates[final] = env
                if updates:
                    later = later | updates
            tails[cursor] = later
        self.tails[key] = tails, index
        return later

    def candidates(self, branch, prefix, options, index, max_depth):
        """Return lower sort keys covering every valid completion of this heap item."""
        for steps in range(max(1, 2 - len(prefix)), max_depth - len(prefix) + 1):
            for final, env in self._tails_at(branch, options, steps, index, seed=not prefix):
                strong, distinguishing, strict, supported = env.primary
                labels = 0
                repeated = env.repeated
                junctions, intensity = env.junctions, 0.0
                if prefix:
                    for peak in (prefix[0].source, *(edge.target for edge in prefix)):
                        a, b, c, value = self.peak_features(final, peak)
                        strong += a
                        distinguishing += b
                        junctions += c
                        intensity += value
                    for edge in prefix:
                        strict += edge.strict
                        supported += edge.candidate is not None
                        mask = self._mask(edge.labels)
                        repeated |= bool(labels & mask)
                        labels |= mask
                    repeated |= bool(labels & env.labels)
                    precursor_start = prefix[0].source is None
                else:
                    precursor_start = env.precursor_start
                for increment in env.intensities:
                    intensity += increment
                length = len(prefix) + steps
                # An empty identity sorts ahead of every real path. Ties in
                # the numeric fields still require a concrete expansion.
                rank = (-strong, -distinguishing, -(strict == length), -strict, -supported, -repeated,
                        -junctions, -intensity, not precursor_start, -length, ())
                yield final, rank

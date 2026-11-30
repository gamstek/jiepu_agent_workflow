# Sources and implementation scope

The online interface shapes were checked against the user's downloaded Google
Mass Spectrometry plugin 1.0.0 (`mass-spectrometry-1.0.0-source`). Its source
declares Copyright 2026 Google LLC and Apache-2.0 for software. This module is a
separate implementation using httpx and scipy. It does not import, execute, or
bundle the Google skill scripts or their third-party runtimes.

References:

- Google overview: https://deepmind.google/blog/interpreting-mass-spectra-with-google-antigravity/
- MoNA API: https://mona.fiehnlab.ucdavis.edu/rest
- MoNA license: https://mona.fiehnlab.ucdavis.edu/documentation/license
- GNPS2: https://gnps2.org/
- fastMASST: https://github.com/mwang87/FastMASST
- Hungarian assignment: https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linear_sum_assignment.html

Google's MoNA script documents Spring Filter strict comparisons and string-valued
precursor metadata, pagination and client-side numeric validation; its GNPS
script documents `/search`, `/search/status/{id}`, `/search/result/{id}` and
`/gnpsspectrum?SpectrumID=...`. The sample caffeine peak list is the public
example in that package, with its label isolated in a separate offline file.

The local cosine score uses intensity power 1, m/z power 0, exact one-to-one
maximum-weight assignment, and max(ppm window, absolute Da window). It differs
from the main project's greedy square-root-intensity cosine and from the
package's absolute-window-only matchms scoring. Scores must not be pooled.

Retrieved records retain their individual license and provenance. Availability,
rate limits and per-record annotation quality belong to the external services.
This is a reproduction of online spectral retrieval capability, not a claim to
reproduce Google's unrestricted Internet baseline or benchmark accuracy.

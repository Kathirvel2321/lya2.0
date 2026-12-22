# Local catalogue cost · 13 December 2026

The [measurement](measure.py) starts a new synthetic service in a temporary folder. It creates one note, corrects it 19 times, recalls it, forgets it, then verifies absence. It reopens the service before turn 11. It calls the service directly with fake contexts. No Oracle, network, live client authentication or personal records participate.

| Measure | [Initial run](baseline.json) | [Repeat](repeat.json) |
| --- | ---: | ---: |
| Confirmed turns | 23 | 23 |
| Median write time | 2,741 ms | 1,947 ms |
| p95 write time | 3,275 ms | 2,172 ms |
| Median process CPU per write | 2,656 ms | 1,859 ms |
| Peak process working set | 168,681,472 bytes | 168,902,656 bytes |
| Initial logical file size | 529,776 bytes | 529,776 bytes |
| Final logical file size | 3,267,737 bytes | 3,267,737 bytes |
| Initial and final version directories | 2 → 44 | 2 → 44 |

The repeat followed removal of an unused experimental command-line switch from the benchmark. Each report contains its own script hash. The [metrics helper](metrics.py) sums file lengths after each operation and ignores links. It uses the Windows [peak working set](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters) of the entire test process. Neither allocated disk blocks nor transient peak disk usage are measured. Two [metric tests](check_metrics.py) passed.

The two-slot backup bounds its own entries. Older immutable source and publication directories still accumulate. The final read refused the forgotten value, but that does not establish physical erasure from old ciphertext. Do not automatically delete these directories. A retention policy must protect current and pending recovery material, verify ownership and handle interruptions. Work on retention was deferred when the owner redirected the storage work toward the [Oracle-free note route](../../cloud/portable_notes/README.md).

On 14 December the [opt-in retention comparison](../2026-12-13-generation-retention/README.md) repeated the workload on newly generated data. The historical measurements above remain the unmaintained baseline.

Run with the existing SQLCipher test driver and a filesystem that permits temporary hard links.

```powershell
.\.venv-ui\Scripts\python.exe -B review/2026-12-13-catalogue-resources/check_metrics.py
.\.venv-ui\Scripts\python.exe -I -B review/2026-12-13-catalogue-resources/measure.py
```

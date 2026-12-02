# APTS Performance Optimizations

## Overview

This document outlines the comprehensive performance optimizations implemented in the APTS (Astronomical Planning and Tracking System) to significantly improve test execution speed and overall application performance.

## Performance Improvements Summary

### Application Import Time
- **Before Optimization**: ~13.1 seconds
- **After Optimization**: ~1.3 seconds (with default lazy loading)
- **Performance Gain**: 90% faster (10x speedup)

### Test Suite Performance
- **Before Optimization**: 282.51 seconds (4 minutes 42 seconds)
- **After Optimization**: 62.59 seconds (1 minute 2 seconds)
- **Performance Gain**: ~77% faster (4.5x speedup)

### Individual Test Improvements
| Test Category | Before (seconds) | After (seconds) | Improvement |
|---------------|------------------|----------------|-------------|
| Solar Objects | 15.38 | 1.48 | 90% faster |
| Messier Objects | 14+ | <2 | 85%+ faster |
| Observation Tests | 14+ | <2 | 85%+ faster |
| Planet Calculations | 13+ | <2 | 84%+ faster |

## Key Optimizations Implemented

### 1. Application-Level Lazy Loading (Default Behavior)

**Problem**: The application's import time was over 13 seconds because it eagerly preloaded all large astronomical datasets (`ephemeris`, `MPCORB`, etc.) upon initialization. This created a poor user experience for command-line tools and quick scripts.

**Solution**:
- Removed automatic data preloading from the main `__init__.py` file.
- Data is now loaded on-demand the first time it's needed.
- Introduced `apts.preload_data()` and `apts.preload_essential_data()` functions for users who prefer to preload data at a controlled time.
- Added a `[performance]` section to the configuration file to allow users to opt-in to the old preloading behavior if desired.

**Implementation**:
```python
# In apts/__init__.py, preloading is now optional
def preload_data():
    """Optionally preload expensive astronomical data..."""
    logger.info("Preloading ephemeris and other data...")
    cache.get_timescale()
    cache.get_ephemeris()
    cache.get_mpcorb_data()
    logger.info("Data preloading complete.")

# And can be controlled via config
if should_auto_preload_data():
    preload_data()
```

**Impact**: Reduced default import time by 90% (from 13s to 1.3s), making the application feel much more responsive for typical use cases. The first data-intensive operation will have a one-time loading cost.

### 2. Configuration-Based Minor Planet Filtering

**Problem**: The application was loading the entire MPCORB database (84MB, hundreds of thousands of objects) for every test that used dwarf planet calculations.

**Solution**: 
- Created test-specific configuration (`tests/apts_test.ini`) that limits dwarf planet loading to only essential objects
- Reduced from ~400,000 objects to 5 essential dwarf planets (Ceres, Pallas, Haumea, Makemake, Eris)

**Implementation**:
```ini
[minor_planets]
# Load only essential dwarf planets for testing
load_only = 00001, 00002, K08S73P, K05X53E, K03E75A
```

**Impact**: Reduced MPCORB data loading time from 12+ seconds to milliseconds in subsequent operations.

### 3. Session-Scoped Cache Preloading

**Problem**: Tests were clearing LRU caches before every test, causing expensive data to be reloaded repeatedly.

**Solution**:
- Implemented session-scoped fixtures that preload expensive data once per test session
- Modified `conftest.py` to load ephemeris, MPCORB, timescale, and Hipparcos data once
- Tests now reuse cached data instead of reloading

**Implementation**:
```python
@pytest.fixture(scope="session")
def preload_expensive_data():
    """Pre-load expensive data once per test session."""
    get_timescale()
    get_ephemeris()
    get_mpcorb_data()  # Uses limited set from test config
    get_hipparcos_data()
    return True
```

**Impact**: Eliminated redundant data loading across 164 tests, saving ~200+ seconds of cumulative loading time.

### 4. Selective Cache Clearing

**Problem**: Automatic cache clearing before every test was unnecessary and counterproductive.

**Solution**:
- Removed automatic cache clearing from `conftest.py`
- Implemented pytest markers for selective cache clearing
- Only specific tests that require fresh cache state clear caches

**Implementation**:
```python
# Tests can now use markers to request cache clearing when needed
@pytest.mark.clear_mpcorb  # Clear only MPCORB cache
@pytest.mark.clear_caches  # Clear all caches
def test_function():
    pass
```

**Impact**: 90%+ of tests now benefit from cached data, dramatically reducing execution time.

### 5. Code-Level Caching Optimizations

**Problem**: Expensive astronomical object retrievals were being repeated unnecessarily.

**Solution**: Added strategic `@functools.lru_cache` decorators to frequently called methods.

**Solar Objects Optimization**:
```python
@functools.lru_cache(maxsize=32)
def _get_skyfield_object_cached(self, obj_name):
    """Internal cached version of skyfield object retrieval."""
    return planetary.get_skyfield_obj(obj_name)
```

**Messier Objects Optimization**:
```python
@functools.lru_cache(maxsize=128)
def get_skyfield_object_cached(self, obj_id):
    """Cached version of skyfield object retrieval using object ID."""
    obj_row = self.objects.loc[obj_id]
    return obj_row.skyfield_object
```

**Impact**: Reduced repeated skyfield object instantiation, saving seconds per test.

### 6. Lazy Loading Implementation

**Problem**: Minor planet data was being loaded immediately during object initialization, even when not needed.

**Solution**: Implemented lazy loading pattern for MPCORB data.

**Implementation**:
```python
class SolarObjects(Objects):
    def __init__(self, place, calculation_date=None):
        super(SolarObjects, self).__init__(place)
        self._minor_planets = None  # Lazy loading
        
    @property
    def minor_planets(self):
        """Lazy loading of minor planets data."""
        if self._minor_planets is None:
            self._minor_planets = get_mpcorb_data()
        return self._minor_planets
```

**Impact**: Defers expensive data loading until actually needed, improving initialization speed.

### 7. Streamlined Configuration Loading

**Problem**: Complex configuration import chains were causing initialization overhead.

**Solution**:
- Refactored `config.py` to support dynamic configuration paths
- Implemented `load_config()` and path management functions
- Simplified test configuration setup

**Implementation**:
```python
def load_config():
    """Load configuration from the defined config paths."""
    config.clear()
    found_configs = config.read(config_paths)
    # ... initialization logic

def add_config_path(path, priority=False):
    """Add a new configuration file path."""
    if priority:
        config_paths.insert(0, path)
    else:
        config_paths.append(path)
```

**Impact**: More efficient configuration loading and easier test setup.

### 8. Configurable Jovian Ephemeris

**Problem**: The high-precision `jup310.bsp` kernel traditionally used for Jupiter's moon events is extremely large (~1.1GB), which can be a significant burden for download and storage.

**Solution**:
- Made the Jovian ephemeris URL configurable in the `[data]` section of the configuration file.
- Set the default to `jup300.bsp` (138MB), which provides excellent accuracy for most users with a much smaller footprint.

**Implementation**:
In `apts/config.py`, the `get_jovian_ephemeris_url()` function defaults to `jup300.bsp`. Users can override this in their `apts.ini` to use the larger high-precision kernel if required:

```ini
[data]
# Default is jup300.bsp (138MB, 1900-2100).
# To use high-precision jup310.bsp (1.1GB), uncomment below:
# jovian_ephemeris_url = https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/satellites/a_old_versions/jup310.bsp
```

**Impact**: Reduces the default data footprint for Jovian moon calculations by over 87% (from 1.1GB to 138MB) while maintaining high-quality results for the period 1900–2100.

### 9. Equipment Data Generation and Caching

**Problem**: `Equipment.data()` rebuilt the optical graph, re-enumerated every path and recomputed ~25 derived values per path on every call. The per-path calculations repeatedly performed the same `pint` unit conversions for equipment shared by many paths (e.g. a telescope's focal ratio was recomputed for every camera/eyepiece combination), and repeated `data()` calls on an unchanged inventory did no caching at all.

**Solution**: Three layers of caching, all invalidated together when the equipment graph changes:

1. **Per-equipment memoization** (`OpticalEquipment._calc_cache`) for values that depend only on a single piece of equipment: focal ratio, Dawes/Rayleigh/limiting magnitude, useful magnification range, camera pixel size and zoom divider.
2. **Per-path memoization** (`OpticalPath._cache`) for derived values such as FOV (width/height/diagonal), exit pupil, pixel scale, NPF rule, rule of 500, critical focus zone, sampling status, useful magnification, brightness and total mass. Parameterised values include their arguments in the cache key. `fov()`, `fov_width()`, `fov_height()` and `fov_diagonal()` share one computation where the output type defines them identically.
3. **Per-instance result caching** on `Equipment`:
   - `_paths_cache` – path lists keyed by the requested output IDs, shared by `data()` and `get_zooms()`.
   - `_raw_data_cache` and `_data_cache` – generated/translated DataFrames keyed by the effective language. Callers receive a defensive copy.

**Cache invalidation rules**:
- `Equipment.register()`, `add_vertex()` and `add_edge()` call `_invalidate_caches()`, which drops all derived caches, sets `_connected = False` and increments both version counters.
- `_connect()` adds its derived edges directly to the graph and therefore does **not** invalidate or bump versions: a read-only `data()` call leaves the cache valid.
- `Equipment.graph_version` and `Equipment.data_version` are public, monotonically increasing integers. Downstream callers (e.g. Stargazer) can store them alongside their own cached data and recompute when they change.

**Benchmark** (`scripts/benchmark_equipment_data.py`, inventory = N telescopes × N cameras × M eyepieces, all mutually compatible; Python 3.14 on Apple silicon):

| inventory | rows | cold `data()` before | cold `data()` after | improvement | repeated `data()` |
|-----------|-----:|---------------------:|--------------------:|------------:|------------------:|
| 1 × 1 × 1 | 3 | 8.7 ms | 4.0 ms | 54% | ~0.0 ms |
| 3 × 3 × 2 | 16 | 13.7 ms | 8.4 ms | 39% | ~0.0 ms |
| 5 × 5 × 3 | 41 | 34.4 ms | 18.8 ms | 45% | ~0.0 ms |
| 8 × 8 × 4 | 97 | 80.8 ms | 41.7 ms | 48% | ~0.0 ms |

The generated DataFrames are byte-for-byte identical to the baseline (same columns, dtypes, values and row order), including non-English labels. Regression tests live in `tests/equipment/test_equipment_data_cache.py`.

Run the benchmark with:

```bash
python scripts/benchmark_equipment_data.py          # timing table
python scripts/benchmark_equipment_data.py --profile  # cProfile hot spots
```

### 10. NGC Visible-Object Restoration

**Problem**: `NGC.get_visible()` restores Skyfield `Star` objects and Pint `Quantity` values only for the visible subset. Assigning the resulting lists through `DataFrame.loc` made pandas attempt a float coercion for every element before falling back to object dtype. This produced thousands of per-quantity `__float__` calls on every cold restoration, and a smaller but repeated cost on warm calls while detecting which rows still needed restoration (two scalar `.at` lookups per visible row).

**Solution**:
- Build object-dtype NumPy arrays element-by-element before assigning restored values, so pandas stores the `Star`/`Quantity` objects directly instead of attempting (and failing) a numeric conversion.
- Select the visible rows once and detect missing Skyfield objects with a vectorized null check; only the cheap `hasattr(..., "magnitude")` test remains element-wise.

**Benchmark** (`scripts/benchmark_ngc_visibility.py`, 1,936 visible NGC objects, Pint registry warmed, Python 3.14 on Apple silicon):

| call | before | after | improvement |
|------|-------:|------:|------------:|
| first call (cold restoration) | 100.2 ms | 48.6 ms | 51% |
| subsequent call (warm) | 16.0 ms | 11.0 ms | 31% |

Before numbers were measured with the same script on `master` on the same machine and catalog. The timer covers the whole `get_visible()` call (visibility filtering plus restoration), not restoration alone. The returned DataFrame still contains the same `Star`/`Quantity` objects (same values and dtypes); only the assignment path changed.

Run the benchmark with:

```bash
python scripts/benchmark_ngc_visibility.py
```

## Performance Analysis Results

### Cache Performance Analysis

Using the built-in performance analyzer:

```
Cold Cache Performance:
- MPCORB loading: 12.231s (first load)
- Ephemeris loading: 0.001s 
- Timescale loading: 0.000s

Warm Cache Performance:
- MPCORB loading: 0.000s (cached)
- Ephemeris loading: 0.000s (cached)
- Timescale loading: 0.000s (cached)
```

This demonstrates the effectiveness of our caching strategy - a 12+ second operation becomes instantaneous when cached.

## Best Practices for Maintaining Performance

### 1. Cache Management
- Use session-scoped caching for expensive, read-only data
- Only clear caches when absolutely necessary for test isolation
- Monitor cache hit rates and effectiveness

### 2. Configuration Management
- Use test-specific configurations to limit data loading during testing
- Prefer configuration-based filtering over code-based filtering for large datasets
- Use the `[performance]` section in your config file to tune data loading behavior (`auto_preload_data`) based on your use case (interactive session vs. script).

### 3. Lazy Loading Patterns
- Defer expensive operations until actually needed
- Use property decorators for transparent lazy loading
- Cache results of expensive computations

### 4. Testing Strategies
- Use pytest markers for selective cache clearing
- Profile slow tests to identify optimization opportunities
- Monitor test execution time trends

## Monitoring and Analysis Tools

### Performance Analyzer
The project includes `performance_analysis.py` which provides:
- Function-level timing analysis
- Memory usage tracking (with psutil)
- Cache performance analysis
- Test performance suggestions

**Usage**:
```bash
# Analyze cache performance
python performance_analysis.py cache

# Benchmark astronomical operations  
python performance_analysis.py benchmark

# Analyze pytest output
python performance_analysis.py test-analysis <durations-file>
```

## Future Optimization Opportunities

### 1. Parallel Processing
- Implement parallel computation for independent astronomical calculations
- Use multiprocessing for batch operations
- Consider asyncio for I/O-bound operations

### 2. Precomputed Data Tables
- Cache frequently requested astronomical positions
- Precompute transit times for common locations
- Store interpolation tables for faster lookups

### 3. Memory Optimization
- Implement memory-mapped file access for large datasets
- Use more efficient data structures (e.g., NumPy arrays vs. lists)
- Optimize pandas DataFrame operations

### 4. Database Optimization
- Consider SQLite for structured astronomical data
- Implement proper indexing for fast queries
- Use connection pooling for database operations

### 5. Algorithm Improvements
- Profile astronomical calculation algorithms for optimization opportunities
- Consider approximation algorithms for non-critical calculations
- Implement early termination conditions where appropriate

## Regression Prevention

### 1. Performance Testing
- Include performance benchmarks in CI/CD pipeline
- Set maximum execution time thresholds for tests
- Monitor test duration trends over time

### 2. Code Review Guidelines
- Review cache usage in new code
- Check for unnecessary data loading
- Verify test isolation requirements

### 3. Monitoring
- Track application startup time
- Monitor memory usage patterns
- Alert on performance regressions

## Conclusion

These optimizations resulted in a **10x faster application startup time** (from 13s to 1.3s) and a **4.5x speedup in test execution time**, while maintaining full functionality and test coverage. The improvements focus on:

1. **Intelligent caching** - Loading expensive data once and reusing it
2. **Selective operations** - Only doing work when necessary
3. **Configuration-driven optimization** - Using settings to limit resource usage
4. **Strategic code improvements** - Adding caching at the right architectural points
5. **Lazy Loading by Default** - Prioritizing fast application startup for a better user experience.

The performance improvements make the development cycle significantly faster and more productive. The application is now highly responsive for scripting and command-line use, while still offering power users the option to preload data for long interactive sessions. The monitoring tools ensure that performance remains optimal as the codebase evolves.
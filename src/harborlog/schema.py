"""Database schema: append-only migrations.

Never edit a shipped migration; add the next one to the last
schema_migrations chunk module (or a new chunk, imported below).
Versions must stay contiguous from 1, which store.migrate checks
before applying anything.
"""

from __future__ import annotations

from harborlog.schema_migrations_1 import MIGRATIONS_1
from harborlog.schema_migrations_2 import MIGRATIONS_2
from harborlog.schema_migrations_3 import MIGRATIONS_3
from harborlog.schema_migrations_4 import MIGRATIONS_4
from harborlog.schema_migrations_5 import MIGRATIONS_5
from harborlog.schema_migrations_6 import MIGRATIONS_6
from harborlog.schema_migrations_7 import MIGRATIONS_7
from harborlog.schema_migrations_8 import MIGRATIONS_8
from harborlog.schema_migrations_9 import MIGRATIONS_9
from harborlog.schema_migrations_10 import MIGRATIONS_10
from harborlog.schema_migrations_11 import MIGRATIONS_11
from harborlog.schema_migrations_12 import MIGRATIONS_12
from harborlog.schema_migrations_13 import MIGRATIONS_13
from harborlog.schema_migrations_14 import MIGRATIONS_14
from harborlog.schema_migrations_15 import MIGRATIONS_15
from harborlog.schema_migrations_16 import MIGRATIONS_16
from harborlog.schema_migrations_17 import MIGRATIONS_17
from harborlog.schema_migrations_18 import MIGRATIONS_18
from harborlog.schema_migrations_19 import MIGRATIONS_19
from harborlog.schema_migrations_20 import MIGRATIONS_20
from harborlog.schema_migrations_21 import MIGRATIONS_21
from harborlog.schema_migrations_22 import MIGRATIONS_22
from harborlog.schema_migrations_23 import MIGRATIONS_23
from harborlog.schema_migrations_24 import MIGRATIONS_24
from harborlog.schema_migrations_25 import MIGRATIONS_25
from harborlog.schema_migrations_26 import MIGRATIONS_26
from harborlog.schema_migrations_27 import MIGRATIONS_27
from harborlog.schema_migrations_28 import MIGRATIONS_28

# Append-only migrations, in version order across the chunk modules.
MIGRATIONS: tuple[tuple[int, str], ...] = (
    MIGRATIONS_1
    + MIGRATIONS_2
    + MIGRATIONS_3
    + MIGRATIONS_4
    + MIGRATIONS_5
    + MIGRATIONS_6
    + MIGRATIONS_7
    + MIGRATIONS_8
    + MIGRATIONS_9
    + MIGRATIONS_10
    + MIGRATIONS_11
    + MIGRATIONS_12
    + MIGRATIONS_13
    + MIGRATIONS_14
    + MIGRATIONS_15
    + MIGRATIONS_16
    + MIGRATIONS_17
    + MIGRATIONS_18
    + MIGRATIONS_19
    + MIGRATIONS_20
    + MIGRATIONS_21
    + MIGRATIONS_22
    + MIGRATIONS_23
    + MIGRATIONS_24
    + MIGRATIONS_25
    + MIGRATIONS_26
    + MIGRATIONS_27
    + MIGRATIONS_28
)

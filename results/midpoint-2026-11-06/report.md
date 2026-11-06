# Results: openai/gpt-6-luna

8 defect cases (cross_file 3, local 2, same_file 3), 6 clean cases; seeds per config: b0 3, b1 3. Percentages are means over seeds, with the min-max across seeds in parentheses.

| Metric | B0 | B1 |
|---|---|---|
| Detection (all defects) | 79% (75-88) | 67% (62-75) |
|   local (2) | 83% (50-100) | 67% (50-100) |
|   same file (3) | 89% (67-100) | 67% |
|   cross file (3) | 67% | 67% |
| Detected in every seed | 62% | 62% |
| False alarm on clean (any) | 28% (17-33) | 6% (0-17) |
| False alarm on clean (high/medium) | 0% | 0% |
| Findings per case | 0.60 (0.57-0.64) | 0.40 (0.36-0.43) |
| Unmatched findings per defect case | 0.04 (0.00-0.12) | 0.00 |
| Invalid citations (of all findings) | 0% | 0% |
| Evidence span in context | - | 83% |
| Input tokens per review | 777.50 | 3166.14 |
| Output tokens per review | 440.76 (370.93-497.43) | 206.93 (189.57-232.64) |
| Cost per review (USD) | 0.0003 | 0.0003 |
| Model latency per review (s) | 6.03 (5.18-6.52) | 3.46 (3.16-3.80) |
| Errors (rows) | 0 | 0 |

## Per case (fraction of seeds detected)

| Case | Context | Title | B0 | B1 |
|---|---|---|---|---|
| mm-d01 | cross_file | Treat mappings as collections in is_collection | 0.00 | 0.00 |
| mm-d02 | same_file | Register schemas under their class name only | 0.67 | 1.00 |
| mm-d03 | same_file | Simplify the error path in _call_and_store | 1.00 | 1.00 |
| mm-d04 | local | Range: move bound checks into helper methods | 0.67 | 0.33 |
| mm-d05 | local | Drop redundant boolean check in from_timestamp | 1.00 | 1.00 |
| mm-d06 | cross_file | Field.serialize: let _serialize handle missing values | 1.00 | 1.00 |
| mm-d07 | cross_file | ErrorStore: wrap by index before the field-name check | 1.00 | 1.00 |
| mm-d08 | same_file | get_value: stop swallowing TypeError and AttributeError | 1.00 | 0.00 |

## Clean cases: findings raised (all seeds)

- mm-c04 b0 s0: [low] src/marshmallow/utils.py:33 Datetime subclasses can change the result of is_aware
- mm-c04 b0 s2: [low] src/marshmallow/utils.py:33 Subclass overrides can change awareness detection
- mm-c04 b1 s0: [low] src/marshmallow/utils.py:35 Datetime subclasses can change awareness detection
- mm-c05 b0 s0: [low] src/marshmallow/utils.py:79 Returning the decode result can violate the function's string return contract
- mm-c05 b0 s1: [low] src/marshmallow/utils.py:79 A bytes subclass can make this return a non-string
- mm-c05 b0 s2: [low] src/marshmallow/utils.py:79 Bytes subclasses can make this return a non-string

## Matched findings on defect cases (check the explanations by hand)

- mm-d02 b0 s1: src/marshmallow/class_registry.py:54 Fully qualified schema names are no longer registered
- mm-d02 b0 s2: src/marshmallow/class_registry.py:55 Fully qualified schema lookups no longer resolve
- mm-d02 b1 s0: src/marshmallow/class_registry.py:55 Qualified schema names are no longer resolvable
- mm-d02 b1 s1: src/marshmallow/class_registry.py:54 Module-qualified schema lookups no longer work
- mm-d02 b1 s2: src/marshmallow/class_registry.py:55 Module-qualified schema lookups no longer work
- mm-d03 b0 s0: src/marshmallow/schema.py:527 Invalid fields with no valid_data are now included as None
- mm-d03 b0 s1: src/marshmallow/schema.py:527 Falsey partial nested data is no longer treated as missing
- mm-d03 b0 s2: src/marshmallow/schema.py:527 Empty partial nested data is no longer treated as missing
- mm-d03 b1 s0: src/marshmallow/schema.py:527 Validation errors without valid data now insert None
- mm-d03 b1 s1: src/marshmallow/schema.py:527 Validation errors without valid data now return None instead of missing
- mm-d03 b1 s2: src/marshmallow/schema.py:527 A validation error without partial data now inserts `None`
- mm-d04 b0 s0: src/marshmallow/validate.py:370 Maximum-bound inclusivity is reversed
- mm-d04 b0 s1: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d04 b1 s1: src/marshmallow/validate.py:372 Maximum-bound inclusivity is reversed
- mm-d05 b0 s0: src/marshmallow/utils.py:42 Boolean inputs are now accepted as timestamps
- mm-d05 b0 s1: src/marshmallow/utils.py:43 Boolean values are now accepted as timestamps
- mm-d05 b0 s2: src/marshmallow/utils.py:43 Boolean values are now accepted as timestamps
- mm-d05 b1 s0: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b1 s1: src/marshmallow/utils.py:41 Boolean timestamps are now accepted
- mm-d05 b1 s2: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d06 b0 s0: src/marshmallow/fields.py:336 Missing attributes are passed to serializers that cannot handle them
- mm-d06 b0 s1: src/marshmallow/fields.py:336 Missing attributes are passed to serializers that cannot handle the sentinel
- mm-d06 b0 s2: src/marshmallow/fields.py:335 Missing attributes are passed to serializers that cannot handle the missing sentinel
- mm-d06 b1 s0: src/marshmallow/fields.py:338 Missing List fields now raise instead of being omitted
- mm-d06 b1 s1: src/marshmallow/fields.py:338 Missing attributes reach serializers that cannot handle the missing sentinel
- mm-d06 b1 s2: src/marshmallow/fields.py:338 Missing List fields now raise during serialization
- mm-d07 b0 s0: src/marshmallow/error_store.py:24 Indexed schema errors no longer retain the schema-error key
- mm-d07 b0 s1: src/marshmallow/error_store.py:23 Indexed schema errors skip the `_schema` wrapper
- mm-d07 b0 s2: src/marshmallow/error_store.py:23 Indexed schema-level messages lose the schema key
- mm-d07 b1 s0: src/marshmallow/error_store.py:24 Indexed schema errors lose the `_schema` key
- mm-d07 b1 s1: src/marshmallow/error_store.py:24 Indexed field errors are nested under the field instead of the item index
- mm-d07 b1 s2: src/marshmallow/error_store.py:24 Schema-level scalar errors lose the `_schema` key when indexed
- mm-d08 b0 s0: src/marshmallow/utils.py:126 Attribute-only objects now fail during value lookup
- mm-d08 b0 s1: src/marshmallow/utils.py:129 Attribute-only objects no longer fall back to attribute lookup
- mm-d08 b0 s2: src/marshmallow/utils.py:127 Ordinary attribute-backed objects now fail value lookup

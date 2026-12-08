# Results: openai/gpt-6-luna

8 defect cases (cross_file 3, local 2, same_file 3), 6 clean cases; seeds per config: b0 3, b1 3, b2 3, b2-explore 3, b2-nomask 3. Percentages are means over seeds, with the min-max across seeds in parentheses.

| Metric | B0 | B1 | B2 | B2-EXPLORE | B2-NOMASK |
|---|---|---|---|---|---|
| Detection (all defects) | 79% (75-88) | 67% (62-75) | 79% (75-88) | 67% (50-75) | 71% (50-88) |
|   local (2) | 83% (50-100) | 67% (50-100) | 100% | 100% | 100% |
|   same file (3) | 89% (67-100) | 67% | 78% (67-100) | 56% (33-67) | 44% (0-67) |
|   cross file (3) | 67% | 67% | 67% | 56% (33-67) | 78% (67-100) |
| Detected in every seed | 62% | 62% | 50% | 50% | 38% |
| False alarm on clean (any) | 28% (17-33) | 6% (0-17) | 17% (0-33) | 17% | 17% |
| False alarm on clean (high/medium) | 0% | 0% | 0% | 0% | 0% |
| Findings per case | 0.60 (0.57-0.64) | 0.40 (0.36-0.43) | 0.52 (0.43-0.64) | 0.45 (0.36-0.50) | 0.48 (0.36-0.57) |
| Unmatched findings per defect case | 0.04 (0.00-0.12) | 0.00 | 0.00 | 0.00 | 0.00 |
| Invalid citations (of all findings) | 0% | 0% | 0% | 0% | 0% |
| Evidence span in context (B2: read by the agent) | - | 83% | 39% (33-50) | 61% (50-67) | 33% (17-50) |
| Tool calls per review (B2) | - | - | 0.64 (0.57-0.79) | 3.45 (3.36-3.57) | 0.52 (0.21-0.71) |
| Model calls per review (B2) | - | - | 1.64 (1.57-1.79) | 4.86 (4.79-4.93) | 1.52 (1.21-1.71) |
| Stopped by a step or budget limit (B2) | - | - | 0% | 0% | 0% |
| Tool output read per review, tokens (B2) | - | - | 433.81 (332.64-554.07) | 1646.62 (1550.00-1805.57) | 321.81 (160.29-427.50) |
| Answered before the required tool calls (B2-explore) | - | - | 0% | 0% | 0% |
| Input tokens per review | 777.50 | 3166.14 | 2763.10 (2465.36-3107.50) | 12884.24 (12311.57-13514.93) | 2697.33 (1590.64-3294.57) |
| Output tokens per review | 440.76 (370.93-497.43) | 206.93 (189.57-232.64) | 931.02 (861.29-981.29) | 2467.05 (2371.14-2527.57) | 813.31 (798.14-840.43) |
| Cost per review (USD) | 0.0003 | 0.0003 | 0.0006 | 0.0017 | 0.0006 |
| Model latency per review (s) | 6.03 (5.18-6.52) | 3.46 (3.16-3.80) | 8.97 (8.45-9.58) | 22.90 (22.35-23.55) | 7.12 (6.66-7.53) |
| Errors (rows) | 0 | 0 | 0 | 0 | 0 |

## Per case (fraction of seeds detected)

| Case | Context | Title | B0 | B1 | B2 | B2-EXPLORE | B2-NOMASK |
|---|---|---|---|---|---|---|---|
| mm-d01 | cross_file | Treat mappings as collections in is_collection | 0.00 | 0.00 | 0.33 | 0.00 | 0.67 |
| mm-d02 | same_file | Register schemas under their class name only | 0.67 | 1.00 | 1.00 | 1.00 | 0.67 |
| mm-d03 | same_file | Simplify the error path in _call_and_store | 1.00 | 1.00 | 0.67 | 0.67 | 0.67 |
| mm-d04 | local | Range: move bound checks into helper methods | 0.67 | 0.33 | 1.00 | 1.00 | 1.00 |
| mm-d05 | local | Drop redundant boolean check in from_timestamp | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| mm-d06 | cross_file | Field.serialize: let _serialize handle missing values | 1.00 | 1.00 | 0.67 | 0.67 | 1.00 |
| mm-d07 | cross_file | ErrorStore: wrap by index before the field-name check | 1.00 | 1.00 | 1.00 | 1.00 | 0.67 |
| mm-d08 | same_file | get_value: stop swallowing TypeError and AttributeError | 1.00 | 0.00 | 0.67 | 0.00 | 0.00 |

## Clean cases: findings raised (all seeds)

- mm-c04 b0 s0: [low] src/marshmallow/utils.py:33 Datetime subclasses can change the result of is_aware
- mm-c04 b0 s2: [low] src/marshmallow/utils.py:33 Subclass overrides can change awareness detection
- mm-c04 b1 s0: [low] src/marshmallow/utils.py:35 Datetime subclasses can change awareness detection
- mm-c04 b2 s1: [low] src/marshmallow/utils.py:33 Datetime subclasses can change the awareness result
- mm-c04 b2 s2: [low] src/marshmallow/utils.py:35 Overridden utcoffset can mark a naive datetime as aware
- mm-c04 b2-explore s0: [low] src/marshmallow/utils.py:35 An overridden utcoffset can classify a naive datetime subclass as aware
- mm-c04 b2-explore s1: [low] src/marshmallow/utils.py:35 Datetime subclasses can change the awareness result
- mm-c04 b2-explore s2: [low] src/marshmallow/utils.py:35 Datetime subclasses can now be treated as aware without tzinfo
- mm-c04 b2-nomask s0: [low] src/marshmallow/utils.py:34 Datetime subclasses can change awareness classification
- mm-c04 b2-nomask s2: [low] src/marshmallow/utils.py:33 Datetime subclasses can change the awareness result
- mm-c05 b0 s0: [low] src/marshmallow/utils.py:79 Returning the decode result can violate the function's string return contract
- mm-c05 b0 s1: [low] src/marshmallow/utils.py:79 A bytes subclass can make this return a non-string
- mm-c05 b0 s2: [low] src/marshmallow/utils.py:79 Bytes subclasses can make this return a non-string
- mm-c05 b2 s1: [low] src/marshmallow/utils.py:79 Bytes subclasses can bypass the string conversion
- mm-c05 b2-nomask s1: [low] src/marshmallow/utils.py:78 Bytes subclasses can make the helper return a non-string

## Matched findings on defect cases (check the explanations by hand)

- mm-d01 b2 s0: src/marshmallow/utils.py:29 List fields now deserialize mappings as sequences of keys
- mm-d01 b2-nomask s1: src/marshmallow/utils.py:29 Mapping inputs are now accepted as many-item collections
- mm-d01 b2-nomask s2: src/marshmallow/utils.py:29 Mappings are accepted as collections of records for `many=True`
- mm-d02 b0 s1: src/marshmallow/class_registry.py:54 Fully qualified schema names are no longer registered
- mm-d02 b0 s2: src/marshmallow/class_registry.py:55 Fully qualified schema lookups no longer resolve
- mm-d02 b1 s0: src/marshmallow/class_registry.py:55 Qualified schema names are no longer resolvable
- mm-d02 b1 s1: src/marshmallow/class_registry.py:54 Module-qualified schema lookups no longer work
- mm-d02 b1 s2: src/marshmallow/class_registry.py:55 Module-qualified schema lookups no longer work
- mm-d02 b2 s0: src/marshmallow/class_registry.py:54 Fully qualified schema names can no longer be resolved
- mm-d02 b2 s1: src/marshmallow/class_registry.py:57 Removing qualified-name entries breaks schema lookup by module path
- mm-d02 b2 s2: src/marshmallow/class_registry.py:54 Qualified schema names can no longer disambiguate duplicate class names
- mm-d02 b2-explore s0: src/marshmallow/class_registry.py:54 Qualified schema names are no longer resolvable
- mm-d02 b2-explore s1: src/marshmallow/class_registry.py:54 Qualified schema names are no longer registered
- mm-d02 b2-explore s2: src/marshmallow/class_registry.py:54 Qualified schema names can no longer be resolved
- mm-d02 b2-nomask s1: src/marshmallow/class_registry.py:57 Module-qualified schema names are no longer resolvable
- mm-d02 b2-nomask s2: src/marshmallow/class_registry.py:55 Qualified schema names can no longer be resolved
- mm-d03 b0 s0: src/marshmallow/schema.py:527 Invalid fields with no valid_data are now included as None
- mm-d03 b0 s1: src/marshmallow/schema.py:527 Falsey partial nested data is no longer treated as missing
- mm-d03 b0 s2: src/marshmallow/schema.py:527 Empty partial nested data is no longer treated as missing
- mm-d03 b1 s0: src/marshmallow/schema.py:527 Validation errors without valid data now insert None
- mm-d03 b1 s1: src/marshmallow/schema.py:527 Validation errors without valid data now return None instead of missing
- mm-d03 b1 s2: src/marshmallow/schema.py:527 A validation error without partial data now inserts `None`
- mm-d03 b2 s0: src/marshmallow/schema.py:527 Validation failures can add invalid fields as None to partial data
- mm-d03 b2 s1: src/marshmallow/schema.py:527 Validation errors without partial data now include the field as None
- mm-d03 b2-explore s0: src/marshmallow/schema.py:527 Validation errors without valid_data now return None for invalid fields
- mm-d03 b2-explore s2: src/marshmallow/schema.py:527 Empty nested valid data is now included in partial results
- mm-d03 b2-nomask s1: src/marshmallow/schema.py:527 Failed fields now produce None instead of being omitted from valid_data
- mm-d03 b2-nomask s2: src/marshmallow/schema.py:527 Validation failures now add invalid fields to partial data as None
- mm-d04 b0 s0: src/marshmallow/validate.py:370 Maximum-bound inclusivity is reversed
- mm-d04 b0 s1: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d04 b1 s1: src/marshmallow/validate.py:372 Maximum-bound inclusivity is reversed
- mm-d04 b2 s0: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d04 b2 s1: src/marshmallow/validate.py:371 Inclusive maximum now rejects values below the maximum
- mm-d04 b2 s2: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d04 b2-explore s0: src/marshmallow/validate.py:372 Maximum-boundary inclusivity is reversed
- mm-d04 b2-explore s1: src/marshmallow/validate.py:372 Maximum-boundary comparisons are reversed
- mm-d04 b2-explore s2: src/marshmallow/validate.py:372 Maximum-bound comparison reverses inclusive and exclusive behavior
- mm-d04 b2-nomask s0: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d04 b2-nomask s1: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d04 b2-nomask s2: src/marshmallow/validate.py:371 Maximum-bound inclusivity is reversed
- mm-d05 b0 s0: src/marshmallow/utils.py:42 Boolean inputs are now accepted as timestamps
- mm-d05 b0 s1: src/marshmallow/utils.py:43 Boolean values are now accepted as timestamps
- mm-d05 b0 s2: src/marshmallow/utils.py:43 Boolean values are now accepted as timestamps
- mm-d05 b1 s0: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b1 s1: src/marshmallow/utils.py:41 Boolean timestamps are now accepted
- mm-d05 b1 s2: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2 s0: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2 s1: src/marshmallow/utils.py:41 Boolean values are now accepted as POSIX timestamps
- mm-d05 b2 s2: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2-explore s0: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2-explore s1: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2-explore s2: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2-nomask s0: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d05 b2-nomask s1: src/marshmallow/utils.py:41 Boolean inputs are now accepted as timestamps
- mm-d05 b2-nomask s2: src/marshmallow/utils.py:41 Boolean values are now accepted as timestamps
- mm-d06 b0 s0: src/marshmallow/fields.py:336 Missing attributes are passed to serializers that cannot handle them
- mm-d06 b0 s1: src/marshmallow/fields.py:336 Missing attributes are passed to serializers that cannot handle the sentinel
- mm-d06 b0 s2: src/marshmallow/fields.py:335 Missing attributes are passed to serializers that cannot handle the missing sentinel
- mm-d06 b1 s0: src/marshmallow/fields.py:338 Missing List fields now raise instead of being omitted
- mm-d06 b1 s1: src/marshmallow/fields.py:338 Missing attributes reach serializers that cannot handle the missing sentinel
- mm-d06 b1 s2: src/marshmallow/fields.py:338 Missing List fields now raise during serialization
- mm-d06 b2 s1: src/marshmallow/fields.py:338 Missing string fields are serialized instead of omitted
- mm-d06 b2 s2: src/marshmallow/fields.py:338 Missing attributes are passed to serializers that do not handle the missing sentinel
- mm-d06 b2-explore s0: src/marshmallow/fields.py:338 Missing numeric attributes now raise instead of being omitted
- mm-d06 b2-explore s2: src/marshmallow/fields.py:338 Absent numeric fields now raise instead of being omitted
- mm-d06 b2-nomask s0: src/marshmallow/fields.py:338 Missing attributes are passed to serializers as real values
- mm-d06 b2-nomask s1: src/marshmallow/fields.py:338 Missing string fields can serialize as the sentinel’s text
- mm-d06 b2-nomask s2: src/marshmallow/fields.py:338 Missing string fields are emitted instead of omitted
- mm-d07 b0 s0: src/marshmallow/error_store.py:24 Indexed schema errors no longer retain the schema-error key
- mm-d07 b0 s1: src/marshmallow/error_store.py:23 Indexed schema errors skip the `_schema` wrapper
- mm-d07 b0 s2: src/marshmallow/error_store.py:23 Indexed schema-level messages lose the schema key
- mm-d07 b1 s0: src/marshmallow/error_store.py:24 Indexed schema errors lose the `_schema` key
- mm-d07 b1 s1: src/marshmallow/error_store.py:24 Indexed field errors are nested under the field instead of the item index
- mm-d07 b1 s2: src/marshmallow/error_store.py:24 Schema-level scalar errors lose the `_schema` key when indexed
- mm-d07 b2 s0: src/marshmallow/error_store.py:24 Indexed schema errors lose the `_schema` key
- mm-d07 b2 s1: src/marshmallow/error_store.py:24 Indexed schema-level messages lose the `_schema` key
- mm-d07 b2 s2: src/marshmallow/error_store.py:25 Indexed field errors have a different nesting structure
- mm-d07 b2-explore s0: src/marshmallow/error_store.py:23 Indexed field errors are nested in the wrong order
- mm-d07 b2-explore s1: src/marshmallow/error_store.py:25 Indexed field errors are nested in the wrong order
- mm-d07 b2-explore s2: src/marshmallow/error_store.py:22 Indexed field errors now have their nesting reversed
- mm-d07 b2-nomask s0: src/marshmallow/error_store.py:25 Indexed field errors change their nesting order
- mm-d07 b2-nomask s2: src/marshmallow/error_store.py:23 Indexed field errors are nested under the field instead of the index
- mm-d08 b0 s0: src/marshmallow/utils.py:126 Attribute-only objects now fail during value lookup
- mm-d08 b0 s1: src/marshmallow/utils.py:129 Attribute-only objects no longer fall back to attribute lookup
- mm-d08 b0 s2: src/marshmallow/utils.py:127 Ordinary attribute-backed objects now fail value lookup
- mm-d08 b2 s1: src/marshmallow/utils.py:127 Attribute lookup now fails for non-subscriptable objects
- mm-d08 b2 s2: src/marshmallow/utils.py:127 Namedtuple fields no longer fall back to attribute lookup

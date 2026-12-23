Written 2026-12-23. Times are single runs, several at once, without the download.

| Repository | Commit | Files analysed | Functions | Rule candidates | Reviewed by Gemini | Judged suitable | Candidate code share | Analysis (s) |
|---|---|---|---:|---:|---:|---:|---:|---:|
| django-helpdesk/django-helpdesk | `8fa7bb362d` | python 209, javascript 7 | 1,436 | 11 | 11 | 3 | 3.4% | 1.3 |
| paperless-ngx/paperless-ngx | `c4b1c264c9` | python 449, javascript 4, typescript 469 | 8,200 | 61 | 12 | 1 | 2.7% | 19.6 |
| mealie-recipes/mealie | `0a33f31f87` | python 727, javascript 7, typescript 338 | 5,604 | 102 | 102 | 7 | 5.22% | 3.7 |
| documenso/documenso | `1af8027891` | javascript 14, typescript 2492 | 5,331 | 346 | not reviewed | - | 12.14% | 20.2 |
| spring-projects/spring-petclinic | `3be767b4d6` | java 50 | 190 | 1 | not reviewed | - | 0.88% | 0.2 |

## Judged suitable by Gemini

These are one LLM's opinions, not verified results.

- **django-helpdesk/django-helpdesk** `src/helpdesk/email.py::create_object_from_email_message` (PydanticAI): Incoming email descriptions often lack key structured details or clear priorities. An LLM agent wrapper can inspect raw email text to infer missing properties prior to ticket creation without altering original Django database persistence logic.
- **django-helpdesk/django-helpdesk** `src/helpdesk/update_ticket.py::update_ticket` (PydanticAI): When updating tickets, support agents often write brief unstructured notes. An AI agent sidecar listening to update events can summarize resolutions and provide contextual recommendations.
- **django-helpdesk/django-helpdesk** `demodesk/management/commands/demo_data.py::DemoData.create_random_ticket` (PydanticAI): The existing implementation picks ticket titles and conversations from static predefined lists. An LLM agent wrapper can dynamically synthesize realistic user/agent ticket dialogues for interactive product demonstrations.
- **paperless-ngx/paperless-ngx** `src/documents/consumer.py::ConsumerPlugin.run` (PydanticAI): Document ingestion relies on standard text extraction and simple matchers. Adding an agentic sidecar using PydanticAI allows semantic interpretation of complex, unformatted document text (invoices, receipts, contracts) to yield structured metadata schemas without modifying the existing ingestion plugin code.
- **mealie-recipes/mealie** `mealie/services/parser_services/ingredient_parser.py::NLPParser._convert_ingredient` (PydanticAI): Converting non-standard or complex ingredient strings into structured parsed objects often yields low confidence with CRF/spaCy models. A PydanticAI agent wrapper can parse ambiguous syntax as a fallback without touching original NLP parser logic.
- **mealie-recipes/mealie** `mealie/services/scraper/cleaner.py::clean_instructions` (PydanticAI): Recipe scraper instructions come in unpredictable formats across different websites. While standard pattern matching handles common formats, unstructured text or malformed JSON-LD sections frequently fail. A PydanticAI agent wrapper provides structured fallback parsing for unparsed inputs.
- **mealie-recipes/mealie** `mealie/repos/repository_units.py::RepositoryUnit._add_standardized_unit` (PydanticAI): The current code relies on a static lookup table which fails on informal, regional, or unmapped multilingual measurement units. A PydanticAI agent wrapper can infer standard unit classifications and conversion estimates for unmapped inputs.
- **mealie-recipes/mealie** `mealie/services/migrations/cookn.py::CooknMigrator._parse_ingredients` (PydanticAI): Legacy import data often contains corrupt or non-standard formatting across pre-qualifiers, post-qualifiers, and amount strings. While primary deterministic parsing handles standard rows, ambiguous rows benefit from structured LLM extraction.
- **mealie-recipes/mealie** `mealie/services/recipe/recipe_service.py::RecipeService._transform_unit` (PydanticAI): When importing recipes from diverse external sources, unit names often differ slightly (e.g. 'c', 'fl oz', 'g.'). Standard exact/fuzzy string matching often fails and creates duplicate database units. A PydanticAI agent wrapper can match ambiguous unit names to existing database units before falling back to creation.
- **mealie-recipes/mealie** `mealie/services/recipe/import_workflow/steps/resolve_organizers.py::ResolveOrganizersStep.run` (PydanticAI): Scraped recipe metadata is inherently unstructured and noisy. Using a typed PydanticAI agent allows robust semantic classification and schema validation against existing tags and categories without modifying the workflow contract.
- **mealie-recipes/mealie** `mealie/services/openai/openai.py::OpenAIService.transcribe_audio` (PydanticAI): Voice note transcription and multi-modal fallback handling benefit from typed PydanticAI agents that validate output text format and encapsulate fallback API logic cleanly.

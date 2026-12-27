#include <stddef.h>

typedef struct GlossaryIndex GlossaryIndex;

GlossaryIndex *glossary_index_new(const char *terms);
char *glossary_search(const GlossaryIndex *index, const char *query, size_t limit);
void glossary_index_free(GlossaryIndex *index);
void glossary_results_free(char *results);

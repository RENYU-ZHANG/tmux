/* Check client loop membership without starting a server. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "tmux.h"

static void
check_clients(const char *expected)
{
	struct format_tree	*ft;
	char			*result;

	ft = format_create(NULL, NULL, FORMAT_NONE, 0);
	result = format_expand(ft, "#{L:#{client_pid},}");
	if (strcmp(result, expected) != 0) {
		fprintf(stderr, "client loop: expected '%s', got '%s'\n",
		    expected, result);
		exit(1);
	}
	free(result);
	format_free(ft);
}

int
main(void)
{
	struct client	first = { .name = "first", .pid = 11, .references = 1 };
	struct client	middle = { .pid = 22, .references = 1 };
	struct client	last = { .name = "last", .pid = 33, .references = 1 };

	global_options = options_create(NULL);
	global_w_options = options_create(NULL);
	global_s_options = options_create(NULL);
	TAILQ_INIT(&clients);
	check_clients("");
	first.flags = last.flags = CLIENT_IDENTIFIED;
	TAILQ_INSERT_TAIL(&clients, &first, entry);
	TAILQ_INSERT_TAIL(&clients, &middle, entry);
	TAILQ_INSERT_TAIL(&clients, &last, entry);
	check_clients("11,33,");
	middle.flags |= CLIENT_IDENTIFIED;
	middle.name = "middle";
	check_clients("11,22,33,");
	return (0);
}

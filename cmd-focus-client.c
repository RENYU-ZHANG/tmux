/* $OpenBSD$ */

/*
 * Copyright (c) 2009 Nicholas Marriott <nicholas.marriott@gmail.com>
 *
 * Permission to use, copy, modify, and distribute this software for any
 * purpose with or without fee is hereby granted, provided that the above
 * copyright notice and this permission notice appear in all copies.
 *
 * THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
 * WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
 * MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
 * ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
 * WHATSOEVER RESULTING FROM LOSS OF MIND, USE, DATA OR PROFITS, WHETHER
 * IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING
 * OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
 */

#include <sys/types.h>

#include <string.h>

#include "tmux.h"

/* Select one attachment's effective pane without changing its client flags. */
static enum cmd_retval	cmd_focus_client_exec(struct cmd *, struct cmdq_item *);

const struct cmd_entry cmd_focus_client_entry = {
	.name = "focus-client",

	.args = { "Pc:t:", 0, 0, NULL },
	.usage = "[-P] -c target-client -t target-pane",
	.target = { 't', CMD_FIND_PANE, 0 },
	.flags = CMD_CLIENT_CFLAG,
	.exec = cmd_focus_client_exec
};

static int
cmd_focus_client_conflict(struct client *tc, struct cmd_find_state *target,
    int shared_change, int zoom_change)
{
	struct client		*c;
	struct client_window	*cw;

	TAILQ_FOREACH(c, &clients, entry) {
		if (c == tc || c->session == NULL)
			continue;
		if (c->session == target->s && c->session->curw != target->wl)
			return (1);
		if (c->session->curw->window != target->w)
			continue;
		if (zoom_change)
			return (1);
		if (!shared_change)
			continue;
		if (~c->flags & CLIENT_ACTIVEPANE)
			return (1);
		cw = server_client_get_client_window(c, target->w->id);
		if (cw == NULL || cw->pane == NULL)
			return (1);
	}
	return (0);
}

static enum cmd_retval
cmd_focus_client_exec(struct cmd *self, struct cmdq_item *item)
{
	struct args		*args = cmd_get_args(self);
	struct client		*tc = cmdq_get_target_client(item), *c;
	struct cmd_find_state	*target = cmdq_get_target(item);
	struct window		*w = target->w;
	struct window_pane	*wp = target->wp;
	struct client_window	*cw;
	int			 zoom_change, shared_change;

	if (!args_has(args, 'c') || !args_has(args, 't') ||
	    *args_get(args, 't') == '\0') {
		cmdq_error(item, "focus-client requires an explicit client and pane");
		return (CMD_RETURN_ERROR);
	}
	TAILQ_FOREACH(c, &clients, entry) {
		if (c != tc && c->session != NULL &&
		    strcmp(c->name, tc->name) == 0) {
			cmdq_error(item, "ambiguous client: %s", tc->name);
			return (CMD_RETURN_ERROR);
		}
	}
	zoom_change = !window_pane_visible(wp);
	shared_change = wp != w->active &&
	    (zoom_change || (~tc->flags & CLIENT_ACTIVEPANE));
	if (args_has(args, 'P') && cmd_focus_client_conflict(tc, target,
	    shared_change, zoom_change)) {
		cmdq_error(item, "switching would move another client's "
		    "selected window or pane");
		return (CMD_RETURN_ERROR);
	}

	if (shared_change) {
		if (window_push_zoom(w, 0, 1))
			server_redraw_window(w);
		window_redraw_active_switch(w, wp);
		window_set_active_pane(w, wp, 1);
		if (window_pop_zoom(w))
			server_redraw_window(w);
	}
	if (tc->flags & CLIENT_ACTIVEPANE) {
		/* Set the destination pin before publishing the session change. */
		cw = server_client_get_client_window(tc, w->id);
		if (cw != NULL && cw->pane != NULL)
			cw->pane = wp;
		else if (wp != w->active) {
			cw = server_client_add_client_window(tc, w->id);
			cw->pane = wp;
		}
	}
	session_set_current(target->s, target->wl);
	server_client_set_session_focus(tc, target->s, 0);
	cmd_find_from_winlink_pane(cmdq_get_current(item), target->wl, wp, 0);
	return (CMD_RETURN_NORMAL);
}

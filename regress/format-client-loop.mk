# From a configured tmux build, use GNU make with this additional makefile.
# make -f Makefile -f /path/to/regress/format-client-loop.mk check-client-loop
.PHONY: check-client-loop
check-client-loop: regress-client-loop
	./regress-client-loop

regress-client-loop: $(tmux_OBJECTS) $(tmux_DEPENDENCIES) $(srcdir)/regress/format-client-loop.c
	$(COMPILE) -Dmain=tmux_main -c $(srcdir)/tmux.c -o regress-tmux-main.o
	$(COMPILE) -c $(srcdir)/regress/format-client-loop.c -o regress-client-loop.o
	$(LINK) regress-client-loop.o regress-tmux-main.o \
	    $(filter-out tmux.o,$(tmux_OBJECTS)) $(tmux_LDADD) $(LIBS)
	$(RM) regress-client-loop.o regress-tmux-main.o

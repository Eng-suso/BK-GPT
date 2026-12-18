/*
 * GT-01: a stand-in for the Xeger class that MINERful's trace maker expects on its classpath.
 *
 * The MINERful.jar shipped with the Declare log generator calls nl.flotsam.xeger.Xeger, but
 * the package does not include it, and Maven Central does not carry it either. This class is
 * written for DeliR: same constructor and generate() method, a random walk over the
 * dk.brics automaton of the regular expression. MINERful itself is only executed, never
 * modified or copied (LIC-01).
 *
 * Unlike the original it is seedable: the walk uses java.util.Random seeded by the system
 * property gt01.seed, so a given model and seed always give the same traces.
 */
package nl.flotsam.xeger;

import java.util.List;
import java.util.Random;

import dk.brics.automaton.Automaton;
import dk.brics.automaton.RegExp;
import dk.brics.automaton.State;
import dk.brics.automaton.Transition;

public class Xeger {
    private final Automaton automaton;
    private final Random random;

    public Xeger(String regex) {
        this.automaton = new RegExp(regex).toAutomaton();
        this.random = new Random(Long.getLong("gt01.seed", 0L));
    }

    public String generate() {
        StringBuilder builder = new StringBuilder();
        State state = automaton.getInitialState();
        while (true) {
            List<Transition> transitions = state.getSortedTransitions(true);
            if (transitions.isEmpty()) {
                return builder.toString();
            }
            // In an accepting state, stopping is one more option among the transitions.
            int options = transitions.size() + (state.isAccept() ? 1 : 0);
            int option = random.nextInt(options);
            if (state.isAccept() && option == transitions.size()) {
                return builder.toString();
            }
            Transition transition = transitions.get(option);
            int span = transition.getMax() - transition.getMin() + 1;
            builder.append((char) (transition.getMin() + random.nextInt(span)));
            state = transition.getDest();
        }
    }
}

DeliR - submission to the Process Discovery Contest 2027
Author: Sohayb Raqaq

Self-contained: Windows x64, no installation, no network access, no database.
Unzip anywhere and run:

  Discover.bat <training log> <model>
  Classify.bat <test log> <base log> <model> <classified log>

All parameters are paths without extension, as in the call for submissions.

Discover.bat writes one file, <model>.delir. It holds a BPMN diagram and the
behaviour a diagram cannot express (long-distance dependencies, how unusual
each step is in its context). Because of the second part the model has to be
evaluated with Classify.bat, not with a generic BPMN or Petri net classifier.

Classify.bat writes <classified log>.xes: the test log with the boolean
attribute pdc:isPos on every trace. It is true if the trace is closer to the
model than the trace at the same position in the base log: fewer corrections
per event and, on a tie, a less unusual course.

Training traces marked with pdc:isPos = false are not learned from.
Both programs end with exit code 0 on success.

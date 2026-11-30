## Display of molecular structure and properties

Whenever possible, the program will present one or more interactive three-dimensional model of 
the molecule, which are embedded instances of the  [Jmol](http://www.jmol.org/) structure viewer. The different types of model that can appear, depending on job type, include
- `builder`. The xyz file containing the input geometry, if the geometry is specified with a file reference rather than inline. Jmol contains some basic editing capabilities that allow the molecular structure to be changed. They can be accessed by clicking near the top left corner of the editing pane, and then clicking the `Save` button to commit the changed structure.
- `initial structure`. The actual computed input geometry, evaluated by running Molpro. This allows inline geometries, possibly in Z-matrix format, to be viewed but not edited.
- `current structure`. The latest structure in the output: the final structure after any geometry optimisation, or the structure so far while a job is still running. It is shown together with animated normal vibrational modes if these have been computed. After a geometry optimisation, the `Step` slider selects any intermediate geometry of the optimisation (step 0 is the starting geometry), showing its energy and gradient norm. A graph of the energy (left axis) and gradient norm (logarithmic, right axis) against step is also shown, and clicking or dragging on it selects a step. `Animate` plays through the whole sequence, smoothly interpolating between steps. Vibrational modes apply to the final geometry only, so their controls are disabled while another step is selected or playing.
- `Canonical`, `Intrinsic Bond`,.... If requested in the input, then three-dimensional orbital contours are presented. Some controls are presented; further options are available through raw Jmol commands.


The full Jmol menu is available, together with an box that accepts any [Jmol scripting command](https://chemapps.stolaf.edu/jmol/docs), and together these allow finer control of the display, as well as the export of images.

Some of the Jmol settings - presently the degree of transparency orbitals - are initialised with values from iMolpro's settings. Use the `Settings` or `Preferences` menu to edit these.
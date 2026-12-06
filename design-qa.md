# field guide visual review

**Final result: passed**

Compared the [Field Guide concept](design/field-guide/reference.png) and the [rendered homepage](design/field-guide/desktop.jpg) at 1487 × 1058. The reference image and browser capture share the same pixel dimensions. The desktop browser used a 1487 × 1058 CSS viewport with one captured pixel per CSS pixel. Both show the top of the homepage with search and navigation closed. The [mobile capture](design/field-guide/mobile.jpg) uses a 390 × 844 viewport. These captures record the local build reviewed on 6 December 2026.

## comparison and changes

| Surface | Finding and resolution |
| --- | --- |
| Desktop composition | The first build inherited a narrow documentation grid. At the reference width the illustration and integration links occupied a smaller area than in the selected concept. Widened the homepage grid, gave more of the hero to the image, enlarged the actions and extended the pine band to both edges. The final capture shows both outcomes and all three integration links in the first screen. |
| Typography and controls | Georgia provides the heavy two-line question, italic outcomes and serif navigation. System sans-serif keeps instructions readable and avoids downloading fonts. The title wraps after “should” at the desktop reference width. Button text fits and the quickstart has the most prominent fill. |
| Colour and imagery | Paper, charcoal and yellow follow the lab site. Pine supports the integration links. The illustration retains the etched robot, floor marker and dashed route. The figure has text describing the scene and its caption identifies the simulated command. |
| Responsive navigation | At 390 pixels the actions precede the illustration. The two decisions and the integration links stack. The mobile drawer opened and its Quickstart link reached the exercise. The document and viewport widths matched at both sizes. |
| Interaction and evidence | Followed both homepage routes, opened the macOS instructions and found the named download links. A Nav2 search returned 35 documents. The browser reported no console errors during these checks. Both archive URLs returned the expected bytes and checksums over HTTP. The embedded browser did not report a download-completion event. Saving files through a user's normal browser and macOS security prompts remain part of the launch pilot. |

## release checks

The strict site build and documentation checks passed. The first-time user timing and assistive-technology trials remain open in the [first-use plan](docs/project/website-first-use-plan.md).

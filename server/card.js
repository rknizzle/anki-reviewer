// Runs in every card's page, before the card's own scripts. render.py calls handheld.* once the page has loaded.
//
// How image occlusion shapes are stored, and which are drawn on which side, was checked against Anki 25.09.5:
// ts/routes/image-occlusion/ (review.ts, review.scss, shapes/, tools/lib.ts), rslib/src/cloze.rs and
// rslib/src/image_occlusion/. This is our own code, not a copy: Anki is AGPL.
"use strict";

(() => {
    const MARGIN = 10; // the same as in render.py
    const MIN_TABLE_ZOOM = 0.6;
    const ATOMIC_HEIGHT = 120; // boxes and table rows up to this tall stay on one page
    const OCCLUSION = "#image-occlusion-container, #io-wrapper"; // Anki's own, and the older add-on's

    // Anki's card templates call these. The drawing waits for handheld.layout(), so that a card whose template never
    // calls them is covered too.
    const setup = () => Promise.resolve();
    window.anki = { imageOcclusion: { setup }, setupImageCloze: setup };

    const force = (element, styles) => {
        for (const [name, value] of Object.entries(styles)) {
            element.style.setProperty(name, value, "important");
        }
    };

    // Loading

    async function loaded() {
        for (const image of document.images) {
            image.loading = "eager";
        }
        let waiting;
        do {
            waiting = [...document.images].filter((image) => !image.complete);
            await Promise.all(waiting.map((image) =>
                new Promise((done) => {
                    image.addEventListener("load", done);
                    image.addEventListener("error", done);
                })
            ));
            await Promise.all([...document.images].map((image) => image.decode().catch(() => {})));
            await document.fonts.ready;
        } while (waiting.length);
        for (const animation of document.getAnimations()) {
            try {
                animation.finish();
            } catch {
                animation.cancel(); // it never ends
            }
        }
    }

    // Image occlusion

    let occlusion = null;

    /** What Anki left in the page about one shape. Positions and sizes are fractions of the image's. */
    function readShape(element) {
        const data = element.dataset;
        const number = (text) => (text === undefined ? NaN : Number(text));
        const shape = {
            kind: data.shape,
            ordinal: Number(data.ordinal),
            hideAll: data.occludeinactive === "1",
            fill: data.fill,
            left: number(data.left) || 0,
            top: number(data.top) || 0,
            angle: ((number(data.angle) || 0) / 10000) * 2 * Math.PI, // stored in 10000ths of a turn
        };
        let sizes = [];
        if (shape.kind === "rect") {
            sizes = [shape.width, shape.height] = [number(data.width), number(data.height)];
        } else if (shape.kind === "ellipse") {
            const [rx, ry] = [number(data.rx), number(data.ry)];
            sizes = [shape.width, shape.height] = [2 * rx, 2 * ry];
        } else if (shape.kind === "polygon") {
            shape.points = (data.points || "").split(" ").map((pair) => pair.split(",").map(Number));
            const good = shape.points.length > 2 && shape.points.every((p) => p.length === 2 && p.every(Number.isFinite));
            sizes = [good ? 1 : NaN];
        } else if (shape.kind === "text") {
            shape.lines = (data.text || "").split("\n");
            shape.fontSize = number(data.fontSize) || null;
            shape.scale = number(data.scale) || 1;
        } else {
            sizes = [NaN];
        }
        if (!sizes.every((size) => size > 0 && size < Infinity)) {
            throw new Error("one of its occlusion shapes is damaged");
        }
        return shape;
    }

    const readShapes = (name) => [...document.querySelectorAll(`div.${name}[data-ordinal]`)].map(readShape);

    function colors(canvas) {
        const style = getComputedStyle(canvas);
        const read = (name, normal) => style.getPropertyValue(name).trim() || normal;
        const border = (name, normal) => {
            const [width, ...color] = read(name, "").split(/\s+/);
            return { width: Number.isNaN(parseFloat(width)) ? 1 : parseFloat(width), color: color.join(" ") || normal };
        };
        return {
            active: { fill: read("--active-shape-color", "#ff8e8e"), border: border("--active-shape-border", "#212121") },
            inactive: {
                fill: read("--inactive-shape-color", "#ffeba2"),
                border: border("--inactive-shape-border", "#212121"),
            },
            highlight: {
                fill: read("--highlight-shape-color", "#ff8e8e00"),
                border: border("--highlight-shape-border", "#ff8e8e"),
            },
        };
    }

    /** A shape's outline on the canvas, and the points that bound it. Everything turns around its top left corner. */
    function outline(shape, context) {
        const { width: W, height: H } = context.canvas;
        const [left, top] = [shape.left * W, shape.top * H];
        const [cos, sin] = [Math.cos(shape.angle), Math.sin(shape.angle)];
        const turn = (x, y) => [left + x * cos - y * sin, top + x * sin + y * cos];
        const path = new Path2D();

        if (shape.kind === "polygon") {
            // Its points say what it looks like, and left and top where it is. Anki ignores its angle.
            const minX = Math.min(...shape.points.map(([x]) => x));
            const minY = Math.min(...shape.points.map(([, y]) => y));
            const points = shape.points.map(([x, y]) => [left + (x - minX) * W, top + (y - minY) * H]);
            points.forEach(([x, y]) => path.lineTo(x, y));
            path.closePath();
            return { path, points };
        }

        let text = null;
        let [width, height] = [shape.width * W, shape.height * H];
        if (shape.kind === "text") {
            const size = (shape.fontSize ? shape.fontSize * H : 40) * shape.scale;
            text = { font: `${size}px Arial` };
            context.font = text.font;
            context.textBaseline = "top";
            const letter = context.measureText("M");
            text.lineHeight = 1.5 * (letter.actualBoundingBoxAscent + letter.actualBoundingBoxDescent);
            const padding = 5 * shape.scale;
            width = Math.max(...shape.lines.map((line) => context.measureText(line).width)) + padding;
            height = shape.lines.length * text.lineHeight + padding;
        }
        let points = [turn(0, 0), turn(width, 0), turn(width, height), turn(0, height)];
        if (shape.kind === "ellipse") {
            path.ellipse(...turn(width / 2, height / 2), width / 2, height / 2, shape.angle, 0, 2 * Math.PI);
        } else {
            if (!shape.angle) {
                // Whole pixels, outwards, so that nothing shows through at the edges.
                const [x0, y0, x1, y1] = [left, top, left + width, top + height].map((at, i) =>
                    i < 2 ? Math.floor(at + 0.01) : Math.ceil(at - 0.01)
                );
                points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
            }
            points.forEach(([x, y]) => path.lineTo(x, y));
            path.closePath();
        }
        return { path, points, text };
    }

    function drawShape(context, shape, look, fill) {
        const { path, text } = outline(shape, context);
        context.save();
        context.fillStyle = text ? "#ffffff" : look.fill;
        if (fill && !text) {
            context.fillStyle = fill;
        }
        context.fill(path);
        if (text) {
            context.translate(shape.left * context.canvas.width, shape.top * context.canvas.height);
            context.rotate(shape.angle);
            context.font = text.font;
            context.textBaseline = "top";
            context.fillStyle = "#000000";
            if (shape.fill) {
                context.fillStyle = shape.fill;
            }
            shape.lines.forEach((line, i) => context.fillText(line, 0, i * text.lineHeight));
        } else if (look.border.width) {
            context.strokeStyle = look.border.color;
            context.lineWidth = look.border.width;
            context.stroke(path);
        }
        context.restore();
    }

    /** Draws the shapes as Anki does, over the image at its current size. */
    function drawShapes() {
        const { canvas, active, inactive, highlight, colors } = occlusion;
        [canvas.width, canvas.height] = occlusion.size;
        const context = canvas.getContext("2d");
        for (const shape of active) {
            drawShape(context, shape, colors.active);
        }
        context.save();
        for (const shape of highlight) {
            // On the back, a shape that overlaps the answer would hide it. Anki has a button for that, but the device
            // doesn't, so cut the answer out of the others.
            const others = new Path2D();
            others.rect(0, 0, canvas.width, canvas.height);
            others.addPath(outline(shape, context).path);
            context.clip(others, "evenodd");
        }
        for (const shape of inactive.filter((shape) => shape.hideAll)) {
            drawShape(context, shape, colors.inactive, shape.fill);
        }
        context.restore();
        for (const shape of highlight) {
            drawShape(context, shape, colors.highlight);
        }
    }

    function resize(width, height) {
        occlusion.size = [width, height];
        force(occlusion.container, { width: `${width}px`, height: `${height}px` });
        drawShapes();
    }

    /** The box around the shapes being asked, on the canvas: [left, top, right, bottom]. */
    function boxAround(shapes) {
        const context = occlusion.canvas.getContext("2d");
        const points = shapes.flatMap((shape) => outline(shape, context).points);
        const [xs, ys] = [points.map(([x]) => x), points.map(([, y]) => y)];
        return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    }

    /** Covers the image and fits it on one screen under its header. Throws if anything is in doubt. */
    function setUpOcclusion(isFront) {
        const container = document.getElementById("image-occlusion-container");
        const canvas = document.getElementById("image-occlusion-canvas");
        const image = container && container.querySelector("img");
        if (!isFront && !canvas) {
            return; // someone's own template, which shows the back without masks
        }
        if (!image || !canvas || !container.contains(canvas)) {
            throw new Error("its occlusion has no image or nowhere to draw");
        }
        if (!image.naturalWidth || !image.naturalHeight) {
            throw new Error("its occlusion image can't be loaded");
        }
        occlusion = {
            container,
            canvas,
            active: readShapes("cloze"), // the ones being asked, on the front, and labels (number 0), on both sides
            inactive: readShapes("cloze-inactive"),
            highlight: readShapes("cloze-highlight"), // the ones being asked, on the back
            colors: colors(canvas),
        };
        occlusion.asked = isFront ? occlusion.active.filter((shape) => shape.ordinal !== 0) : occlusion.highlight;
        if (!occlusion.asked.length) {
            throw new Error("its occlusion has no shape to ask about");
        }
        document.getElementById("toggle")?.remove(); // Anki's button to show the masks

        const nothing = { margin: 0, padding: 0, border: 0, "max-width": "none", "max-height": "none", "min-width": 0,
            "min-height": 0, transform: "none", "box-sizing": "border-box" };
        force(container, { ...nothing, position: "relative", margin: "0 auto", "aspect-ratio": "auto", display: "block" });
        for (const layer of container.querySelectorAll("img, canvas")) {
            force(layer, { ...nothing, position: "absolute", left: 0, top: 0, width: "100%", height: "100%",
                "object-fit": "fill", "object-position": "0 0" });
        }

        const above = container.getBoundingClientRect().top + scrollY;
        let height = innerHeight - MARGIN - above;
        if (height < innerHeight / 2) {
            height = innerHeight - 2 * MARGIN; // the header is long, so the image gets the next page
        }
        const scale = Math.min((innerWidth - 2 * MARGIN) / image.naturalWidth, height / image.naturalHeight);
        // An even width, so that it's centered on whole pixels.
        const size = [2 * Math.round((image.naturalWidth * scale) / 2), Math.round(image.naturalHeight * scale)];
        resize(...size.map((length) => Math.max(length, 2)));
        for (const shape of occlusion.asked) {
            const [left, top, right, bottom] = boxAround([shape]);
            if (right <= 0 || bottom <= 0 || left >= occlusion.size[0] || top >= occlusion.size[1]) {
                throw new Error("one of its occlusion shapes is outside the image");
            }
        }
        occlusion.zoom = scale < 0.5;
    }

    /** Shows only the image, twice as big, around the shape being asked. */
    function zoom() {
        const { container, asked, size } = occlusion;
        document.body.replaceChildren(container);
        for (const image of container.querySelectorAll("img")) {
            image.style.removeProperty("visibility");
        }
        resize(...size.map((length) => 2 * length));
        const screen = [innerWidth, innerHeight];
        let box = boxAround(asked);
        if (box[2] - box[0] > screen[0] || box[3] - box[1] > screen[1]) {
            box = boxAround(asked.slice(0, 1));
        }
        const [left, top] = screen.map((room, axis) => {
            const length = occlusion.size[axis];
            const start = Math.max(box[axis], 0);
            const end = Math.min(box[axis + 2], length);
            return Math.round(
                length <= room ? (room - length) / 2 : Math.min(0, Math.max(room - length, (room - start - end) / 2)),
            );
        });
        force(container, { position: "fixed", margin: 0, left: `${left}px`, top: `${top}px` });
        return true;
    }

    // These two are for checking a front: see _check_covered() in render.py.

    function hideImage() {
        for (const image of occlusion.container.querySelectorAll("img")) {
            force(image, { visibility: "hidden" });
        }
        return true;
    }

    /** Black where the shapes being asked are, and white everywhere else. */
    function showAskedShapes() {
        const context = occlusion.canvas.getContext("2d");
        context.fillStyle = "#ffffff";
        context.fillRect(0, 0, ...occlusion.size);
        context.fillStyle = "#000000";
        for (const shape of occlusion.asked) {
            context.fill(outline(shape, context).path);
        }
        return true;
    }

    /** The older add-on's cards lay a picture of the masks over the image. */
    function checkOlderOcclusion() {
        const overlay = document.getElementById("io-overlay");
        if (overlay && ![...overlay.querySelectorAll("img")].some((image) => image.naturalWidth)) {
            throw new Error("the picture that covers its image can't be loaded");
        }
    }

    // Fitting the width

    /** The width inside an element's parent. */
    function room(element) {
        const parent = element.parentElement;
        const style = getComputedStyle(parent);
        const inside = parent.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
        const most = innerWidth - 2 * MARGIN;
        return inside > 0 ? Math.min(inside, most) : most;
    }

    function fitTable(table) {
        const tooWide = () => table.getBoundingClientRect().width > room(table) + 1;
        if (!tooWide()) {
            return;
        }
        force(table, { width: "auto", "min-width": 0, "max-width": "100%" });
        if (!tooWide()) {
            return;
        }
        force(table, { zoom: Math.max(MIN_TABLE_ZOOM, (room(table) - 1) / table.getBoundingClientRect().width) });
        if (!tooWide()) {
            return;
        }
        // It's as small as it may get, so break words and drop the widths it asks for.
        for (const element of table.querySelectorAll("*")) {
            if (element.matches("img, video, canvas, svg")) {
                force(element, { "min-width": 0, "max-width": "100%", height: "auto" });
            } else if (element instanceof HTMLElement) {
                force(element, { width: "auto", "min-width": 0, "overflow-wrap": "anywhere" });
            }
        }
        if (tooWide()) {
            force(table, { width: "100%", "table-layout": "fixed" });
        }
    }

    function fitWidth() {
        const elements = [...document.body.querySelectorAll("*")].filter(
            (element) => element instanceof HTMLElement && !element.closest(OCCLUSION),
        );
        for (const element of elements) {
            const style = getComputedStyle(element);
            if (style.whiteSpace === "nowrap" || style.whiteSpace === "pre") {
                force(element, { "white-space": style.whiteSpace === "pre" ? "pre-wrap" : "normal" });
            }
            // Nothing can scroll on the device.
            if (/auto|scroll/.test(style.overflow) && element.scrollHeight > element.clientHeight) {
                force(element, { height: "auto", "max-height": "none", overflow: "visible" });
            }
        }
        const drawings = [...document.body.querySelectorAll("svg")].filter((svg) => !svg.parentElement.closest("svg"));
        for (const element of [...elements, ...drawings]) {
            if (element.closest("table")) {
                continue;
            }
            const { left, right } = element.getBoundingClientRect();
            if (left < MARGIN - 1 || right > innerWidth - MARGIN + 1) {
                force(element, { "min-width": 0, "max-width": "100%", "box-sizing": "border-box" });
                if (element.matches("svg[viewBox]")) {
                    force(element, { height: "auto" });
                }
            }
            if (getComputedStyle(element).display === "grid" && element.scrollWidth > element.clientWidth + 1) {
                force(element, { display: "block" }); // columns of a fixed width go one under the other
            }
        }
        elements.filter((element) => element.matches("table") && !element.parentElement.closest("table")).forEach(fitTable);
    }

    // Finding where a page may end

    function isDecorated(style) {
        return style.backgroundImage !== "none" || !/^rgba\(.*, 0\)$|^transparent$/.test(style.backgroundColor)
            || ["Top", "Right", "Bottom", "Left"].some((side) => parseFloat(style[`border${side}Width`]) > 0);
    }

    /** Everything a page shouldn't cut through, as [left, top, right, bottom, is it text]. */
    function findBlocks() {
        const blocks = [];
        const add = (rect, isText) => {
            const [top, bottom] = [rect.top + scrollY, rect.bottom + scrollY];
            if (rect.width > 0 && bottom > Math.max(top, 0) && rect.right > 0 && rect.left < innerWidth) {
                blocks.push([rect.left, top, rect.right, bottom, isText]);
            }
        };
        const isVisible = (element) => element.checkVisibility({ opacityProperty: true, visibilityProperty: true });

        const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        const range = document.createRange();
        while (texts.nextNode()) {
            const node = texts.currentNode;
            if (node.data.trim() && isVisible(node.parentElement)) {
                range.selectNodeContents(node);
                for (const line of range.getClientRects()) {
                    add(line, true);
                }
            }
        }
        for (const element of document.body.querySelectorAll("*")) {
            if (!isVisible(element) || element.parentElement.closest("svg")) {
                continue;
            }
            const rect = element.getBoundingClientRect();
            if (element.matches("img, svg, canvas, video, iframe, object, embed, input, button, select, textarea, hr")) {
                add(rect, false);
            } else if (rect.height <= ATOMIC_HEIGHT || !element.hasChildNodes()) {
                if (element.matches("tr") || isDecorated(getComputedStyle(element))) {
                    add(rect, false);
                }
            }
        }
        return blocks;
    }

    /** Where the answer's line is, and where what follows it starts. */
    function findAnswer() {
        const mark = document.getElementById("answer");
        if (!mark || !mark.checkVisibility()) {
            return null;
        }
        const { top, bottom } = mark.getBoundingClientRect();
        return [top + scrollY, (mark.matches("hr") ? bottom : top) + scrollY];
    }

    window.handheld = {
        /** Gets a loaded page ready for its picture, and says what's where. */
        async layout([isFront, isOcclusion]) {
            await loaded();
            if (isFront) {
                checkOlderOcclusion();
            }
            document.getElementById("io-revl-btn")?.remove(); // the older add-on's button to show the masks
            fitWidth();
            if (isOcclusion) {
                setUpOcclusion(isFront);
            }
            const blocks = findBlocks();
            const box = occlusion && occlusion.container.getBoundingClientRect();
            return {
                blocks,
                answer: findAnswer(),
                height: Math.ceil(Math.max(document.documentElement.scrollHeight, ...blocks.map((block) => block[3]))),
                occlusion: box && [box.left, box.top + scrollY, box.width, box.height],
                zoom: Boolean(occlusion && occlusion.zoom),
            };
        },
        zoom,
        hideImage,
        showAskedShapes,
    };
})();

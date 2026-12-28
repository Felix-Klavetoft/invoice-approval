const marked = (key, on) => {
	for (const each of document.querySelectorAll("[data-value]")) {
		if (each.dataset.value === key) {
			each.classList.toggle("marked", on);
		}
	}
};

const keyOf = (event) => event.target.closest("[data-value]")?.dataset.value;

for (const [start, end] of [["pointerover", "pointerout"], ["focusin", "focusout"]]) {
	document.addEventListener(start, (event) => marked(keyOf(event), true));
	document.addEventListener(end, (event) => marked(keyOf(event), false));
}

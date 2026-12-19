// Fixed rules for reviewing other people's code (the project's own ESLint config is ignored on purpose).
import js from "@eslint/js";
import globals from "globals";
import security from "eslint-plugin-security";
import tseslint from "typescript-eslint";

const code = ["**/*.{js,jsx,mjs,cjs,ts,tsx}"];
const ts = ["**/*.ts", "**/*.tsx"];

export default [
  { ignores: ["**/node_modules/**", "**/dist/**", "**/build/**", "**/.git/**", "**/vendor/**", "**/coverage/**", "**/*.min.js"] },
  js.configs.recommended,
  security.configs.recommended,
  ...tseslint.configs.recommended.map((c) => ({ ...c, files: ts })),
  {
    files: code,
    languageOptions: { ecmaVersion: "latest", sourceType: "module", globals: { ...globals.browser, ...globals.node }, parserOptions: { ecmaFeatures: { jsx: true } } },
    linterOptions: { reportUnusedDisableDirectives: "off" },
    rules: { "security/detect-object-injection": "off", "security/detect-non-literal-fs-filename": "off" },
  },
  { files: ts, rules: { "no-undef": "off", "no-unused-vars": "off" } },
];

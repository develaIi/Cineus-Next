import ts from "typescript-eslint";
export default [
  {
    files: ["src/**/*.ts", "src/**/*.tsx"],
    ignores: ["src/api.d.ts"],
    languageOptions: {
      parser: ts.parser,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: { "@typescript-eslint": ts.plugin },
    rules: {
      "@typescript-eslint/no-explicit-any": "error",
      "@typescript-eslint/no-unused-vars": "error",
      "no-debugger": "error",
      "no-constant-condition": "error",
    },
  },
];

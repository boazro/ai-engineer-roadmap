import projects from "../../projects.json";

type Props = { project: string; onChange: (id: string) => void };

export default function ProjectPicker({ project, onChange }: Props) {
  return (
    <select value={project} onChange={(e) => onChange(e.target.value)}>
      {projects.map((p) => (
        <option key={p.id} value={p.id}>
          {p.name}
        </option>
      ))}
    </select>
  );
}

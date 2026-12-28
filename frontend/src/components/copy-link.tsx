export function CopyLink({ name }: { id: number; name: string }) {
  return (
    <>
      <button type="button" aria-label={`複製連結：${name}`} />
      <span role="status" />
    </>
  );
}
